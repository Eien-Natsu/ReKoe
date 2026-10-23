package org.eien.rekoe;

import org.junit.Test;
import java.util.Arrays;
import java.util.Collections;
import static org.junit.Assert.*;

public final class BluetoothAudioTest {
    private final BluetoothAudio.Peer headset = new BluetoothAudio.Peer("AA:BB:CC:DD:EE:01", "Headset", true);
    private final BluetoothAudio.Peer speaker = new BluetoothAudio.Peer("AA:BB:CC:DD:EE:02", "Speaker", false);

    @Test public void staleAddressDoesNotNameOrMatchDisconnectedDevice() {
        assertFalse(BluetoothAudio.connected(speaker.address, Collections.singletonList(headset)));
        assertEquals("", BluetoothAudio.connectedName(speaker.address, true, Collections.singletonList(headset)));
    }
    @Test public void addressedPortMustMatchItsConnectedPeer() {
        assertEquals("Speaker", BluetoothAudio.connectedName(speaker.address, true, Arrays.asList(headset, speaker)));
        assertTrue(BluetoothAudio.connected(headset.address.toLowerCase(), Collections.singletonList(headset)));
    }
    @Test public void sharedPortUsesPlayingPeerOrAnUnambiguousConnection() {
        assertEquals("", BluetoothAudio.connectedName("", false, Arrays.asList(headset, speaker)));
        assertEquals("Headset", BluetoothAudio.connectedName("", true, Arrays.asList(headset, speaker)));
        assertEquals("Speaker", BluetoothAudio.connectedName("", false, Collections.singletonList(speaker)));
    }
    @Test public void sharedPortWithNoConnectionsIsUnavailable() {
        assertFalse(BluetoothAudio.connected("", Collections.emptyList()));
        assertEquals("", BluetoothAudio.connectedName("", true, Collections.emptyList()));
    }
}
