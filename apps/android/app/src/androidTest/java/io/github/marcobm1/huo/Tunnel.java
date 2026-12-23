package io.github.marcobm1.huo;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.content.Intent;
import android.net.VpnService;
import android.os.ParcelFileDescriptor;
import android.util.Log;
import java.io.FileInputStream;
import java.io.IOException;

/**
 * A VPN with the addresses of Tailscale's (100.64.0.0/10) that only looks at what is sent through it. From Android 17 an
 * app needs a permission for "the local network", whose list has that range; this says whether a VPN counts as one.
 * In Java, because the test's own package has no Kotlin library to run with.
 */
public class Tunnel extends VpnService {
    @Override public int onStartCommand(Intent intent, int flags, int id) {
        getSystemService(NotificationManager.class).createNotificationChannel(new NotificationChannel("t", "t", NotificationManager.IMPORTANCE_MIN));
        startForeground(1, new Notification.Builder(this, "t").setSmallIcon(android.R.drawable.ic_dialog_info).build());
        if (prepare(this) != null) { Log.i("HuoTunnel", "Android wants to ask him first"); return START_NOT_STICKY; }
        try {
            ParcelFileDescriptor tunnel = new Builder().setSession("test").addAddress("100.101.102.103", 32).addRoute("100.64.0.0", 10).setBlocking(true).establish();
            if (tunnel == null) { Log.i("HuoTunnel", "no permission"); return START_NOT_STICKY; }
            new Thread(() -> look(tunnel)).start();
            Log.i("HuoTunnel", "up");
        } catch (RuntimeException error) {
            Log.e("HuoTunnel", "not up", error);
        }
        return START_NOT_STICKY;
    }

    private static void look(ParcelFileDescriptor tunnel) {
        byte[] packet = new byte[2000];
        try (FileInputStream in = new FileInputStream(tunnel.getFileDescriptor())) {
            while (in.read(packet) > 0) {
                if ((packet[0] >> 4) != 4) continue;
                Log.i("HuoTunnel", "sent to " + (packet[16] & 255) + "." + (packet[17] & 255) + "." + (packet[18] & 255) + "." + (packet[19] & 255));
            }
        } catch (IOException error) {
            Log.i("HuoTunnel", "down");
        }
    }
}
