// SPDX-License-Identifier: BSD-2-Clause

using System.Collections.Generic;
using ClassicUO.Game;
using ClassicUO.Game.Managers;
using FluentAssertions;
using Xunit;

namespace ClassicUO.UnitTests.Game
{
    public class IdleManagerTests
    {
        [Fact]
        public void IdleWaypoint_InitializesCorrectly()
        {
            var wp = new IdleWaypoint(1420, 1680, 5, 2);

            wp.X.Should().Be(1420);
            wp.Y.Should().Be(1680);
            wp.Z.Should().Be(5);
            wp.Radius.Should().Be(2);
        }

        [Fact]
        public void IdleWaypoint_EnforcesMinimumRadiusOfOne()
        {
            var wp = new IdleWaypoint(100, 200, 0, 0);

            wp.Radius.Should().Be(1);
        }

        [Fact]
        public void IdleManager_SetAndClearWaypoints_WorksCorrectly()
        {
            var idleMgr = new IdleManager(null);

            var list = new List<IdleWaypoint>
            {
                new IdleWaypoint(100, 100, 0, 1),
                new IdleWaypoint(200, 200, 0, 2)
            };

            idleMgr.SetWaypoints(list);
            idleMgr.Waypoints.Should().HaveCount(2);
            idleMgr.CurrentWaypointIndex.Should().Be(0);

            idleMgr.AddWaypoint(new IdleWaypoint(300, 300, 0, 1));
            idleMgr.Waypoints.Should().HaveCount(3);

            idleMgr.ClearWaypoints();
            idleMgr.Waypoints.Should().BeEmpty();
            idleMgr.CurrentWaypointIndex.Should().Be(0);
        }

        [Fact]
        public void IdleManager_PauseAndStop_UpdatesStatus()
        {
            var idleMgr = new IdleManager(null);

            idleMgr.SetWaypoints(new[] { new IdleWaypoint(100, 100, 0, 1) });
            idleMgr.Start(run: true, lockUserInput: true);

            // Without an active player, Start() returns early safely
            idleMgr.IsActive.Should().BeFalse();

            idleMgr.Pause(true);
            idleMgr.IsPaused.Should().BeFalse(); // Not active, pause is ignored safely

            idleMgr.Stop((byte)IdleStatus.CancelledByUser);
            idleMgr.CurrentStatus.Should().Be(IdleStatus.CancelledByUser);
        }
    }
}

