// SPDX-License-Identifier: BSD-2-Clause

using System;
using System.Collections.Generic;
using ClassicUO.Game.Data;
using ClassicUO.Game.GameObjects;
using ClassicUO.Network;
using ClassicUO.Utility.Logging;
using Microsoft.Xna.Framework;

namespace ClassicUO.Game.Managers
{
    public struct IdleWaypoint
    {
        public ushort X;
        public ushort Y;
        public sbyte Z;
        public byte Radius;

        public IdleWaypoint(ushort x, ushort y, sbyte z, byte radius = 1)
        {
            X = x;
            Y = y;
            Z = z;
            Radius = Math.Max((byte)1, radius);
        }
    }

    public enum IdleStatus : byte
    {
        Inactive = 0,
        Moving = 1,
        WaypointReached = 2,
        RouteCompleted = 3,
        Stuck = 4,
        PausedCombat = 5,
        CancelledByUser = 6
    }

    internal sealed class IdleManager
    {
        private const long UPDATE_INTERVAL_MS = 100;
        private const long PATHFIND_COOLDOWN_MS = 800;
        private const long STUCK_TIMEOUT_MS = 5000;
        private const long STUCK_RETRY_INTERVAL_MS = 4000;
        private const int MAX_LOCAL_PATH_DISTANCE = 10;

        private readonly World _world;
        private readonly List<IdleWaypoint> _waypoints = new List<IdleWaypoint>();

        private long _nextTick;
        private long _nextPathfindTick;
        private long _lastMoveTime;
        private long _lastStuckReportTime;
        private Point _lastPosition;
        private bool _wasInWarMode;

        public IdleManager(World world)
        {
            _world = world;
        }

        public bool IsActive { get; private set; }
        public bool IsPaused { get; set; }
        public bool Run { get; set; } = true;
        public bool LockUserInput { get; set; }
        public bool EnableTelemetry { get; set; }
        public bool AutoPauseOnCombat { get; set; } = true;
        public int CurrentWaypointIndex { get; private set; }
        public IdleStatus CurrentStatus { get; private set; } = IdleStatus.Inactive;
        public IReadOnlyList<IdleWaypoint> Waypoints => _waypoints;

        private PlayerMobile Player => _world?.Player;

        public void Start(bool run = true, bool lockUserInput = false, bool enableTelemetry = false)
        {
            if (Player == null)
            {
                return;
            }

            IsActive = true;
            IsPaused = false;
            Run = run;
            LockUserInput = lockUserInput;
            EnableTelemetry = enableTelemetry;
            CurrentStatus = IdleStatus.Moving;

            _lastMoveTime = Time.Ticks;
            _nextPathfindTick = 0;
            _lastStuckReportTime = 0;
            _lastPosition = new Point(Player.X, Player.Y);
            _wasInWarMode = Player.InWarMode;

            Log.Info($"[IdleManager] Started. Waypoints: {_waypoints.Count}, Run: {run}, LockInput: {lockUserInput}");

            ReportStatus(IdleStatus.Moving, (ushort)CurrentWaypointIndex);
        }

        public void Stop(byte reason = (byte)IdleStatus.Inactive)
        {
            bool wasActive = IsActive;

            IsActive = false;
            IsPaused = false;
            CurrentStatus = (IdleStatus)reason;

            if (Player != null && Player.Pathfinder.AutoWalking)
            {
                Player.Pathfinder.StopAutoWalk();
            }

            if (wasActive)
            {
                Log.Info($"[IdleManager] Stopped. Reason: {CurrentStatus}");
                ReportStatus(CurrentStatus, (ushort)CurrentWaypointIndex);
            }
        }

        public void Pause(bool pause)
        {
            if (!IsActive)
            {
                return;
            }

            IsPaused = pause;

            if (pause)
            {
                if (Player != null && Player.Pathfinder.AutoWalking)
                {
                    Player.Pathfinder.StopAutoWalk();
                }
                CurrentStatus = IdleStatus.PausedCombat;
                ReportStatus(IdleStatus.PausedCombat, (ushort)CurrentWaypointIndex);
                Log.Info("[IdleManager] Paused.");
            }
            else
            {
                _lastMoveTime = Time.Ticks;
                _nextPathfindTick = 0;
                if (Player != null)
                {
                    _lastPosition = new Point(Player.X, Player.Y);
                }
                CurrentStatus = IdleStatus.Moving;
                ReportStatus(IdleStatus.Moving, (ushort)CurrentWaypointIndex);
                Log.Info("[IdleManager] Resumed.");
            }
        }

        public void SetWaypoints(IEnumerable<IdleWaypoint> waypoints)
        {
            _waypoints.Clear();
            if (waypoints != null)
            {
                _waypoints.AddRange(waypoints);
            }
            CurrentWaypointIndex = 0;
            _nextPathfindTick = 0;
            Log.Info($"[IdleManager] Loaded {_waypoints.Count} waypoints.");
        }

        public void AddWaypoint(IdleWaypoint wp)
        {
            _waypoints.Add(wp);
            Log.Info($"[IdleManager] Added waypoint #{_waypoints.Count - 1}: ({wp.X}, {wp.Y}, {wp.Z}), radius={wp.Radius}");
        }

        public void ClearWaypoints()
        {
            _waypoints.Clear();
            CurrentWaypointIndex = 0;
            _nextPathfindTick = 0;
            if (Player != null && Player.Pathfinder.AutoWalking)
            {
                Player.Pathfinder.StopAutoWalk();
            }
            Log.Info("[IdleManager] Waypoints cleared.");
        }

        public void Update()
        {
            if (!IsActive || Player == null || Time.Ticks < _nextTick)
            {
                return;
            }

            _nextTick = (long)Time.Ticks + UPDATE_INTERVAL_MS;

            // Handle combat pause/resume automatically if configured
            if (AutoPauseOnCombat)
            {
                bool inWar = Player.InWarMode;
                if (inWar && !_wasInWarMode && !IsPaused)
                {
                    _wasInWarMode = true;
                    Log.Info("[IdleManager] Combat detected, pausing auto-navigation.");
                    Pause(true);
                    return;
                }
                else if (!inWar && _wasInWarMode && IsPaused && CurrentStatus == IdleStatus.PausedCombat)
                {
                    _wasInWarMode = false;
                    Log.Info("[IdleManager] Combat ended, resuming auto-navigation.");
                    Pause(false);
                }
                _wasInWarMode = inWar;
            }

            if (IsPaused || Player.IsDead || Player.IsParalyzed)
            {
                return;
            }

            if (_waypoints.Count == 0 || CurrentWaypointIndex >= _waypoints.Count)
            {
                if (CurrentStatus == IdleStatus.Moving || CurrentStatus == IdleStatus.WaypointReached)
                {
                    CurrentStatus = IdleStatus.RouteCompleted;
                    IsActive = false;
                    if (Player.Pathfinder.AutoWalking)
                    {
                        Player.Pathfinder.StopAutoWalk();
                    }
                    ReportStatus(IdleStatus.RouteCompleted, (ushort)CurrentWaypointIndex);
                    Log.Info("[IdleManager] Route completed.");
                }
                return;
            }

            IdleWaypoint wp = _waypoints[CurrentWaypointIndex];

            Player.GetEndPosition(out int px, out int py, out sbyte pz, out Direction _);

            int dx = wp.X - px;
            int dy = wp.Y - py;
            int dist = Math.Max(Math.Abs(dx), Math.Abs(dy));

            // Reached waypoint?
            if (dist <= Math.Max(1, (int)wp.Radius))
            {
                CurrentStatus = IdleStatus.WaypointReached;
                ReportStatus(IdleStatus.WaypointReached, (ushort)CurrentWaypointIndex);
                Log.Info($"[IdleManager] Waypoint {CurrentWaypointIndex} reached at ({wp.X}, {wp.Y}, {wp.Z}).");

                CurrentWaypointIndex++;
                _lastMoveTime = Time.Ticks;
                _nextPathfindTick = 0;
                _lastPosition = new Point(px, py);

                if (Player.Pathfinder.AutoWalking)
                {
                    Player.Pathfinder.StopAutoWalk();
                }

                if (CurrentWaypointIndex >= _waypoints.Count)
                {
                    CurrentStatus = IdleStatus.RouteCompleted;
                    IsActive = false;
                    ReportStatus(IdleStatus.RouteCompleted, (ushort)CurrentWaypointIndex);
                    Log.Info("[IdleManager] Final destination reached.");
                    return;
                }

                wp = _waypoints[CurrentWaypointIndex];
                dx = wp.X - px;
                dy = wp.Y - py;
                dist = Math.Max(Math.Abs(dx), Math.Abs(dy));
            }

            // Check if player position changed
            if (px != _lastPosition.X || py != _lastPosition.Y)
            {
                _lastPosition = new Point(px, py);
                _lastMoveTime = Time.Ticks;
            }
            else
            {
                // Stuck check
                if (Time.Ticks - _lastMoveTime > STUCK_TIMEOUT_MS)
                {
                    if (Time.Ticks - _lastStuckReportTime > STUCK_RETRY_INTERVAL_MS)
                    {
                        CurrentStatus = IdleStatus.Stuck;
                        _lastStuckReportTime = Time.Ticks;
                        ReportStatus(IdleStatus.Stuck, (ushort)CurrentWaypointIndex);
                        Log.Warn($"[IdleManager] Stuck detected at ({px}, {py}) targeting waypoint {CurrentWaypointIndex} ({wp.X}, {wp.Y}).");
                    }
                }
            }

            // Command movement if not currently auto-walking
            if (!Player.Pathfinder.AutoWalking)
            {
                CurrentStatus = IdleStatus.Moving;

                bool pathStarted = false;

                if (Time.Ticks >= _nextPathfindTick)
                {
                    _nextPathfindTick = (long)Time.Ticks + PATHFIND_COOLDOWN_MS;

                    int targetX = wp.X;
                    int targetY = wp.Y;
                    sbyte targetZ = wp.Z;
                    int targetRadius = Math.Max(1, (int)wp.Radius);

                    // If waypoint is far away, compute a local sub-target within loaded map chunks (<= 10 tiles)
                    if (dist > MAX_LOCAL_PATH_DISTANCE)
                    {
                        double angle = Math.Atan2(dy, dx);
                        targetX = px + (int)Math.Round(Math.Cos(angle) * MAX_LOCAL_PATH_DISTANCE);
                        targetY = py + (int)Math.Round(Math.Sin(angle) * MAX_LOCAL_PATH_DISTANCE);
                        targetRadius = 2;

                        GameObject tile = _world.Map?.GetTile(targetX, targetY, false);
                        targetZ = tile != null ? tile.Z : pz;
                    }

                    pathStarted = Player.Pathfinder.WalkTo(targetX, targetY, targetZ, targetRadius);
                }

                // Fallback: if A* pathfinder could not find a full path, step directly towards waypoint
                if (!pathStarted)
                {
                    StepTowards(px, py, wp.X, wp.Y);
                }
            }
        }

        private void StepTowards(int px, int py, int targetX, int targetY)
        {
            if (Player == null || Player.Walker.StepsCount >= Constants.MAX_STEP_COUNT || Player.Walker.LastStepRequestTime > Time.Ticks)
            {
                return;
            }

            Direction dir = DirectionHelper.DirectionFromPoints(new Point(px, py), new Point(targetX, targetY));
            if (dir == Direction.NONE)
            {
                return;
            }

            if (Player.Walk(dir, Run))
            {
                return;
            }

            // Try adjacent angles (+/- 45 and +/- 90 degrees) to slide around obstacles
            int baseDir = (int)dir & 7;
            int[] offsets = { 1, -1, 2, -2 };
            foreach (int offset in offsets)
            {
                Direction altDir = (Direction)((baseDir + offset + 8) & 7);
                if (Player.Walk(altDir, Run))
                {
                    return;
                }
            }
        }

        private void ReportStatus(IdleStatus status, ushort waypointIndex)
        {
            if (!EnableTelemetry || Player == null || NetClient.Socket == null || !NetClient.Socket.IsConnected)
            {
                return;
            }

            ushort x = ClampUShort(Player.X);
            ushort y = ClampUShort(Player.Y);
            sbyte z = (sbyte)Player.Z;
            ushort hp = ClampUShort((int)Player.Hits);
            ushort maxHp = ClampUShort((int)Player.HitsMax);

            NetClient.Socket.Send_UniversalIdleReport((byte)status, waypointIndex, x, y, z, hp, maxHp);
        }

        private static ushort ClampUShort(int val)
        {
            if (val <= 0) return 0;
            if (val >= ushort.MaxValue) return ushort.MaxValue;
            return (ushort)val;
        }
    }
}
