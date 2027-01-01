// SPDX-License-Identifier: BSD-2-Clause

namespace ClassicUO.Game.GameObjects
{
    internal partial class Mobile
    {
        private bool _auraSeen, _auraWasMounted;

        /// <summary>When this mobile was seen getting on its mount, 0 if it was first seen already riding.</summary>
        private uint _auraMountedAt;

        private uint TrackMounting(bool mounted)
        {
            if (_auraSeen && mounted && !_auraWasMounted)
            {
                _auraMountedAt = Time.Ticks;
            }

            _auraSeen = true;
            _auraWasMounted = mounted;

            return mounted ? _auraMountedAt : 0;
        }
    }
}
