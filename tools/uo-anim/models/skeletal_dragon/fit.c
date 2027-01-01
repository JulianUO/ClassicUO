/* The inner loop of fit.py: how badly a fleshed-out pose misses one view of the art. */
#include <math.h>

#define FAR 8.0f

static void clip(float lo, float hi, int size, int *from, int *to)
{
    *from = lo > 0 ? (int)lo : 0;
    *to = hi + 2 < size ? (int)hi + 2 : size;
}

/* points are (x, y) of every node; tris and bones index them. mask marks the art's
   pixels, away how far each other pixel is from it. */
double miss(const double *points, const int *tris, int ntri, const int *bones, const double *radii, int nbones,
            const unsigned char *mask, const float *away, int width, int height, float *field)
{
    for (int i = 0; i < width * height; i++)
        field[i] = FAR;

    for (int t = 0; t < ntri; t++) {
        const double *a = points + 2 * tris[3 * t], *b = points + 2 * tris[3 * t + 1], *c = points + 2 * tris[3 * t + 2];
        int x0, x1, y0, y1;
        clip(fmin(a[0], fmin(b[0], c[0])), fmax(a[0], fmax(b[0], c[0])), width, &x0, &x1);
        clip(fmin(a[1], fmin(b[1], c[1])), fmax(a[1], fmax(b[1], c[1])), height, &y0, &y1);
        for (int y = y0; y < y1; y++)
            for (int x = x0; x < x1; x++) {
                double px = x + 0.5, py = y + 0.5;
                double u = (b[0] - a[0]) * (py - a[1]) - (b[1] - a[1]) * (px - a[0]);
                double v = (c[0] - b[0]) * (py - b[1]) - (c[1] - b[1]) * (px - b[0]);
                double w = (a[0] - c[0]) * (py - c[1]) - (a[1] - c[1]) * (px - c[0]);
                if ((u >= 0 && v >= 0 && w >= 0) || (u <= 0 && v <= 0 && w <= 0))
                    field[y * width + x] = -1.0f;
            }
    }

    for (int i = 0; i < nbones; i++) {
        const double *a = points + 2 * bones[2 * i], *b = points + 2 * bones[2 * i + 1];
        float ra = radii[2 * i], rb = radii[2 * i + 1], reach = (ra > rb ? ra : rb) + FAR;
        float ax = a[0], ay = a[1], dx = b[0] - ax, dy = b[1] - ay, over = 1.0f / (dx * dx + dy * dy + 1e-9f);
        int x0, x1, y0, y1;
        clip(fmin(a[0], b[0]) - reach, fmax(a[0], b[0]) + reach, width, &x0, &x1);
        clip(fmin(a[1], b[1]) - reach, fmax(a[1], b[1]) + reach, height, &y0, &y1);
        for (int y = y0; y < y1; y++) {
            float py = y + 0.5f - ay;
            float *row = field + y * width;
            for (int x = x0; x < x1; x++) {
                float px = x + 0.5f - ax;
                float s = (px * dx + py * dy) * over;
                s = s < 0 ? 0 : s > 1 ? 1 : s;
                float ex = px - s * dx, ey = py - s * dy;
                float d = sqrtf(ex * ex + ey * ey) - (ra + (rb - ra) * s);
                row[x] = d < row[x] ? d : row[x];
            }
        }
    }

    double spill = 0, missed = 0;
    for (int i = 0; i < width * height; i++) {
        if (field[i] < 0) {
            if (!mask[i])
                spill += away[i] + 1.0f;
        } else if (mask[i]) {
            float d = field[i] + 1.0f;
            missed += d < FAR ? d : FAR;
        }
    }
    return spill * 0.5 + missed;
}
