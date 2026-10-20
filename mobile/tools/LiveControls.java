package org.eien.probe;

import com.android.uiautomator.core.Configurator;
import com.android.uiautomator.core.UiSelector;
import com.android.uiautomator.core.UiObject;
import com.android.uiautomator.testrunner.UiAutomatorTestCase;

public final class LiveControls extends UiAutomatorTestCase {
    public void testVoiceControls() throws Exception {
        Configurator.getInstance().setWaitForIdleTimeout(0);
        assertTrue("Microphone did not start", new UiObject(new UiSelector().text("停止变声")).waitForExists(5000));
        assertFalse(new UiObject(new UiSelector().description("导入音色包")).isEnabled());
        assertFalse(new UiObject(new UiSelector().description("移除当前音色")).isEnabled());
        assertFalse(new UiObject(new UiSelector().description("选择音色")).isEnabled());
        assertFalse(new UiObject(new UiSelector().text("实时监听")).exists());
        UiObject recording = new UiObject(new UiSelector().text("录音"));
        assertTrue(recording.isEnabled());
        if ("toggle".equals(getParams().getString("recording_mode"))) {
            assertFalse(recording.isChecked());
            recording.click();
            Thread.sleep(4000);
            assertTrue(recording.isChecked());
            recording.click();
            Thread.sleep(2000);
            assertFalse(recording.isChecked());
            assertTrue(new UiObject(new UiSelector().text("停止变声")).exists());
            recording.click();
            Thread.sleep(4000);
            assertTrue(recording.isChecked());
        }
    }
}
