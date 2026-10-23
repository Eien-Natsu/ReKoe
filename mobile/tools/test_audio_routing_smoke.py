import unittest

from audio_routing_smoke import active_bluetooth_names, active_media_playing, native_devices


class NativeRoutingTest(unittest.TestCase):
    def test_playback_must_belong_to_the_current_media_device(self):
        dump = """Profile: A2dpService
  mActiveDevice: AA:BB:CC:DD:EE:01
  mDevice: AA:BB:CC:DD:EE:01
    mIsPlaying: false
  mDevice: AA:BB:CC:DD:EE:02
    mIsPlaying: true
Profile: HeadsetService
"""
        self.assertFalse(active_media_playing(dump))
        self.assertTrue(active_media_playing(dump.replace("mActiveDevice: AA:BB:CC:DD:EE:01", "mActiveDevice: AA:BB:CC:DD:EE:02")))
    POLICY = """Outputs dump:
- Output 13 dump:
 AudioTrack Clients:
  Client 1:
  - Port Id: 10 Session Id: 1 UID: 200
  - State: Inactive
  Client 2:
  - Port Id: 11 Session Id: 2 UID: 201
  - State: Active
- Output 29 dump:
 AudioTrack Clients:
  Client 1:
  - Port Id: 12 Session Id: 3 UID: 200
  - State: Active
Inputs dump:
- Input 30 dump:
 AudioRecord Clients:
  Client 1:
  - Port Id: 13 Session Id: 4 UID: 200
  - State: Active
Audio Patches:
  Patch 1: owner uid 1041
    [src  1] Mix ID 1 I/O handle 13
    [sink 1] Device ID 114 AUDIO_DEVICE_OUT_BLUETOOTH_A2DP
  Patch 2: owner uid 1041
    [src  1] Mix ID 7 I/O handle 29
    [sink 1] Device ID 3 AUDIO_DEVICE_OUT_SPEAKER
  Patch 3: owner uid 1041
    [src  1] Device ID 91 AUDIO_DEVICE_IN_BLUETOOTH_SCO_HEADSET
    [sink 1] Mix ID 9 I/O handle 30
Audio Policy Mix:
"""

    def test_uses_active_clients_not_cached_preferred_devices(self):
        self.assertEqual(native_devices(self.POLICY, 200), {"input": {91}, "output": {3}})

    def test_ignores_other_applications(self):
        self.assertEqual(native_devices(self.POLICY, 201), {"input": set(), "output": {114}})
        self.assertEqual(native_devices(self.POLICY, 202), {"input": set(), "output": set()})

    def test_bluetooth_names_follow_active_profiles_not_cached_media_route(self):
        dump = """  Bonded devices:
    AA:BB:CC:DD:EE:01 [ DUAL ] Test Headset
    AA:BB:CC:DD:EE:02 [BR/EDR] Test Speaker
Profile: HeadsetService
  mActiveDevice: AA:BB:CC:DD:EE:01
Profile: A2dpService
  mActiveDevice: AA:BB:CC:DD:EE:01
"""
        self.assertEqual(active_bluetooth_names(dump), {"HeadsetService": "Test Headset", "A2dpService": "Test Headset"})


if __name__ == "__main__": unittest.main()
