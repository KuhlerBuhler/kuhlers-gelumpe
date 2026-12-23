package de.kbproductions.gelumpespike;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Intent;
import android.os.IBinder;
import android.system.Os;
import android.util.Log;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

public class EmulatorService extends Service {
    private static boolean started;

    static native int run(String home, String script);

    @Override public IBinder onBind(Intent intent) { return null; }

    @Override public int onStartCommand(Intent intent, int flags, int id) {
        String channel = "emu";
        getSystemService(NotificationManager.class).createNotificationChannel(
            new NotificationChannel(channel, "Emulator", NotificationManager.IMPORTANCE_LOW));
        startForeground(1, new Notification.Builder(this, channel).setContentTitle("Emulator-Test")
            .setSmallIcon(android.R.drawable.ic_media_play).build());
        if (!started) {
            started = true;
            new Thread(null, this::python, "python", 16 << 20).start();
        }
        return START_NOT_STICKY;
    }

    private void python() {
        try {
            File home = new File(getNoBackupFilesDir(), "python-" + getPackageManager().getPackageInfo(getPackageName(), 0).lastUpdateTime);
            if (!new File(home, "done").exists()) unpack(home);
            File data = new File(getNoBackupFilesDir(), "emulator");
            data.mkdirs();
            Os.setenv("HOME", data.getPath(), true);
            Os.setenv("TMPDIR", getCacheDir().getPath(), true);
            Os.setenv("GELUMPE_JOBS", "1", true);
            Os.setenv("GELUMPE_SD_DIR", data + "/sd", true);
            Os.setenv("GELUMPE_FLASH_DIR", data + "/flash", true);
            Os.setenv("GELUMPE_CACHE_DIR", getCacheDir() + "/emu", true);
            System.loadLibrary("python3.14");
            System.loadLibrary("starter");
            Log.i("gelumpe", "python ended: " + run(home.getPath(), home + "/app/spike/spike.py"));
        } catch (Throwable error) {
            Log.e("gelumpe", "start failed", error);
        }
    }

    private void unpack(File home) throws Exception {
        try (InputStream in = getAssets().open("python.zip"); ZipInputStream zip = new ZipInputStream(in)) {
            byte[] buffer = new byte[1 << 16];
            for (ZipEntry e; (e = zip.getNextEntry()) != null;) {
                File file = new File(home, e.getName());
                if (!file.getCanonicalPath().startsWith(home.getCanonicalPath() + "/")) throw new SecurityException(e.getName());
                if (e.isDirectory()) { file.mkdirs(); continue; }
                file.getParentFile().mkdirs();
                file.delete();
                try (FileOutputStream out = new FileOutputStream(file)) {
                    for (int n; (n = zip.read(buffer)) > 0;) out.write(buffer, 0, n);
                }
                if (file.getName().endsWith(".so")) file.setReadOnly();   // Android refuses to load a writable library from target SDK 37 on
            }
        }
        new File(home, "done").createNewFile();
    }
}
