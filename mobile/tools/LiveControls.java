package org.eien.probe;

import com.android.uiautomator.core.Configurator;
import com.android.uiautomator.core.UiSelector;
import com.android.uiautomator.core.UiObject;
import com.android.uiautomator.testrunner.UiAutomatorTestCase;

public final class LiveControls extends UiAutomatorTestCase {
    private void assertOutput(String label) throws Exception {
        UiSelector selector = new UiSelector();
        selector = "蓝牙媒体（系统当前设备）".equals(label) ? selector.textStartsWith("当前输出 · 蓝牙")
                : selector.text("当前输出 · " + label);
        UiObject route = new UiObject(selector);
        assertTrue("Actual route did not match selection: " + label, route.waitForExists(8000));
        assertFalse(route.getText().contains("尚未生效"));
    }
    private String outputLabel(String key) {
        String value = getParams().getString(key);
        return value == null ? null : new String(android.util.Base64.decode(value, android.util.Base64.URL_SAFE),
                java.nio.charset.StandardCharsets.UTF_8);
    }
    public void testVoiceControls() throws Exception {
        Configurator.getInstance().setWaitForIdleTimeout(0);
        if ("stop".equals(getParams().getString("action"))) {
            int width = getUiDevice().getDisplayWidth(), height = getUiDevice().getDisplayHeight();
            getUiDevice().swipe(width / 2, height * 3 / 4, width / 2, height / 3, 20);
            getUiDevice().swipe(width / 2, height * 3 / 4, width / 2, height / 3, 20);
            assertTrue(new UiObject(new UiSelector().text("停止变声")).click());
            assertTrue(new UiObject(new UiSelector().text("开始变声")).waitForExists(10000)); return;
        }
        assertTrue("Microphone did not start", new UiObject(new UiSelector().text("停止变声")).waitForExists(5000));
        assertFalse(new UiObject(new UiSelector().description("导入音色包")).isEnabled());
        assertFalse(new UiObject(new UiSelector().description("移除当前音色")).isEnabled());
        assertFalse(new UiObject(new UiSelector().description("选择音色")).isEnabled());
        assertFalse(new UiObject(new UiSelector().description("选择输入设备")).isEnabled());
        assertFalse(new UiObject(new UiSelector().text("实时监听")).exists());
        UiObject output = new UiObject(new UiSelector().description("选择输出设备"));
        assertTrue(output.isEnabled());
        String initialOutput = outputLabel("initial_output");
        if (initialOutput != null && !"系统默认".equals(initialOutput))
            assertOutput(initialOutput);
        int outputCount = Integer.parseInt(getParams().getString("output_count", "0"));
        for (int i = 0; i < outputCount; i++) {
            String label = outputLabel("output_" + i);
            output.click();
            UiObject option = new UiObject(new UiSelector().text(label).className("android.widget.CheckedTextView"));
            assertTrue("Output device missing: " + label, option.waitForExists(3000));
            option.click();
            assertTrue("Output selection was not retained: " + label,
                    new UiObject(new UiSelector().description("选择输出设备").text(label)).waitForExists(3000));
            if (!"系统默认".equals(label))
                assertOutput(label);
            assertTrue(new UiObject(new UiSelector().text("停止变声")).exists());
        }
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
