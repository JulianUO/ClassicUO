# AGENTS.md — ClassicUO-Client & UOAscension

## Reglas de Compilación e Interacción de Entornos

1. **Compilación de SphereServer:**
   - Si se solicita compilar SphereServer (`Source-X`), siempre tras compilar con CMake / MSBuild se debe copiar el binario generado (`SphereSvrX64_release.exe` / `SphereSvrX64_nightly.exe`) y `sphere_login_crypto.dll` a la carpeta del servidor runtime: `C:\Users\jrnic\Documents\UOAscension-IA\SphereServer\`.

