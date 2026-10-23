package org.eien.rekoe;

import org.junit.Test;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import static org.junit.Assert.*;

public final class OutputRouterTest {
    private final OutputRouter router = new OutputRouter();
    private final OutputRouter.Device speaker = new OutputRouter.Device(2, "手机扬声器");
    private final OutputRouter.Device headset = new OutputRouter.Device(3, "有线耳麦");
    private final OutputRouter.Device bluetooth = new OutputRouter.Device(8, "蓝牙音频 · 测试音箱");
    private static final class Player implements OutputRouter.Target {
        final List<Integer> calls = new ArrayList<>();
        int route, reject = -1;
        boolean released;
        @Override public boolean prefer(int id) {
            assertFalse("Released player received a routing request", released);
            calls.add(id);
            if (id == reject) return false;
            route = id; return true;
        }
    }
    private void connect() { router.update(Arrays.asList(speaker, headset, bluetooth)); }

    @Test public void defaultRemainsAvailableWithoutExternalDevices() {
        assertEquals(0, router.selected().id);
        assertEquals("系统默认", router.devices().get(0).label);
        router.update(Collections.emptyList());
        assertEquals(1, router.devices().size());
    }
    @Test public void inputChoicesHaveTheirOwnAutomaticDefault() {
        OutputRouter inputs = new OutputRouter("自动（优先外接麦克风）");
        assertEquals("自动（优先外接麦克风）", inputs.selected().label);
        inputs.update(Collections.singletonList(headset)); inputs.select(headset.id);
        inputs.update(Collections.emptyList());
        assertEquals(0, inputs.selected().id);
        assertEquals("自动（优先外接麦克风）", inputs.selected().label);
    }
    @Test public void headsetAndBluetoothAreIndependentChoices() {
        connect();
        assertEquals(Arrays.asList(0, 2, 3, 8), Arrays.asList(router.devices().get(0).id,
                router.devices().get(1).id, router.devices().get(2).id, router.devices().get(3).id));
        assertTrue(router.select(headset.id));
        assertEquals(headset, router.selected());
        assertTrue(router.select(bluetooth.id));
        assertEquals(bluetooth, router.selected());
    }
    @Test public void selectionBeforePlaybackIsAppliedOnAttach() {
        connect(); router.select(bluetooth.id);
        Player player = new Player();
        assertTrue(router.attach(player));
        assertEquals(bluetooth.id, player.route);
    }
    @Test public void activePlaybackSwitchesWithoutDetach() {
        connect(); Player player = new Player(); router.attach(player);
        assertTrue(router.select(headset.id));
        assertEquals(headset.id, player.route);
        assertTrue(router.select(bluetooth.id));
        assertEquals(bluetooth.id, player.route);
        assertTrue(router.select(0));
        assertEquals(0, player.route);
    }
    @Test public void selectionAppliesToEveryAttachedPlayer() {
        connect(); Player live = new Player(), preview = new Player();
        router.attach(live); router.attach(preview);
        assertTrue(router.select(bluetooth.id));
        assertEquals(bluetooth.id, live.route);
        assertEquals(bluetooth.id, preview.route);
    }
    @Test public void staleChoiceIsRejectedWithoutChangingPlayback() {
        connect(); Player player = new Player(); router.attach(player);
        router.select(headset.id);
        int calls = player.calls.size();
        assertFalse(router.select(99));
        assertEquals(headset, router.selected());
        assertEquals(calls, player.calls.size());
    }
    @Test public void rejectedSwitchRestoresPreviousRoutes() {
        connect(); Player live = new Player(), preview = new Player();
        router.attach(live); router.attach(preview); router.select(headset.id);
        preview.reject = bluetooth.id;
        assertFalse(router.select(bluetooth.id));
        assertEquals(headset, router.selected());
        assertEquals(headset.id, live.route);
        assertEquals(headset.id, preview.route);
    }
    @Test public void disconnectedSelectionFallsBackToSystem() {
        connect(); Player player = new Player(); router.attach(player); router.select(bluetooth.id);
        assertTrue(router.update(Arrays.asList(speaker, headset)));
        assertEquals(0, router.selected().id);
        assertEquals(0, player.route);
    }
    @Test public void unrelatedDeviceChangesKeepChosenOutput() {
        connect(); Player player = new Player(); router.attach(player); router.select(bluetooth.id);
        int calls = player.calls.size();
        assertFalse(router.update(Arrays.asList(speaker, bluetooth)));
        assertEquals(bluetooth, router.selected());
        assertEquals(calls, player.calls.size());
    }
    @Test public void detachedPlayerIsNotUsedAfterRelease() {
        connect(); Player player = new Player(); router.attach(player);
        router.detach(player); player.released = true;
        assertTrue(router.select(bluetooth.id));
        router.update(Collections.singletonList(speaker));
    }
    @Test public void failedAttachDoesNotRegisterPlayer() {
        connect(); router.select(headset.id);
        Player player = new Player(); player.reject = headset.id;
        assertFalse(router.attach(player));
        player.released = true;
        assertTrue(router.select(bluetooth.id));
    }
    @Test public void deviceListIsAnImmutableSnapshot() {
        connect(); List<OutputRouter.Device> before = router.devices();
        router.update(Collections.singletonList(speaker));
        assertEquals(4, before.size());
        try { before.clear(); fail("Device snapshot can be modified"); }
        catch (UnsupportedOperationException expected) { }
    }
    @Test public void changedSystemDefaultIsReappliedWithoutRestoringOldSelection() {
        connect(); Player player = new Player(); router.attach(player); router.select(bluetooth.id);
        router.update(Collections.singletonList(speaker));
        int calls = player.calls.size();
        assertTrue(router.reapply());
        assertEquals(calls + 1, player.calls.size());
        assertEquals(0, player.route);
    }
}
