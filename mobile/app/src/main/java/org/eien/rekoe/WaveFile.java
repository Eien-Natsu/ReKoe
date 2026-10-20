package org.eien.rekoe;

import java.io.*;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;

final class WaveFile implements AutoCloseable {
    private final RandomAccessFile file;
    private long samples;
    WaveFile(File path) throws IOException { file = new RandomAccessFile(path, "rw"); file.setLength(0); file.write(new byte[44]); }
    static short quantize(float value) {
        if (!Float.isFinite(value)) throw new IllegalStateException("推理输出包含无效数值");
        return (short)Math.max(-32768, Math.min(32767, Math.floor(value * 32768.0)));
    }
    void write(short[] pcm) throws IOException {
        ByteBuffer bytes = ByteBuffer.allocate(pcm.length * 2).order(ByteOrder.LITTLE_ENDIAN);
        for (short value : pcm) bytes.putShort(value);
        file.write(bytes.array()); samples += pcm.length;
    }
    public void close() throws IOException {
        long size = samples * 2;
        ByteBuffer header = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN);
        header.put("RIFF".getBytes(java.nio.charset.StandardCharsets.US_ASCII)).putInt((int)(size + 36));
        header.put("WAVEfmt ".getBytes(java.nio.charset.StandardCharsets.US_ASCII)).putInt(16);
        header.putShort((short)1).putShort((short)1).putInt(16000).putInt(32000).putShort((short)2).putShort((short)16);
        header.put("data".getBytes(java.nio.charset.StandardCharsets.US_ASCII)).putInt((int)size);
        try { file.seek(0); file.write(header.array()); }
        finally { file.close(); }
    }
}
