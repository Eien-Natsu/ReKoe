package org.eien.rekoe;

import android.media.AudioDeviceInfo;
import org.junit.Test;
import static org.junit.Assert.*;

public final class InputRoutingTest {
    @Test public void automaticInputPrefersExternalMicrophones() {
        assertTrue(VoiceService.inputPriority(AudioDeviceInfo.TYPE_USB_HEADSET)
                > VoiceService.inputPriority(AudioDeviceInfo.TYPE_WIRED_HEADSET));
        assertTrue(VoiceService.inputPriority(AudioDeviceInfo.TYPE_WIRED_HEADSET)
                > VoiceService.inputPriority(AudioDeviceInfo.TYPE_BLUETOOTH_SCO));
        assertTrue(VoiceService.inputPriority(AudioDeviceInfo.TYPE_BLUETOOTH_SCO)
                > VoiceService.inputPriority(AudioDeviceInfo.TYPE_BUILTIN_MIC));
    }
    @Test public void mediaAndVirtualDevicesAreNotMicrophones() {
        assertEquals(0, VoiceService.inputPriority(AudioDeviceInfo.TYPE_BLUETOOTH_A2DP));
        assertEquals(0, VoiceService.inputPriority(AudioDeviceInfo.TYPE_TELEPHONY));
        assertEquals(0, VoiceService.inputPriority(AudioDeviceInfo.TYPE_REMOTE_SUBMIX));
    }
}
