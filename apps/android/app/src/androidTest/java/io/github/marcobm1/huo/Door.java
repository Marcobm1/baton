package io.github.marcobm1.huo;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;

/** Starts the VPN of the tests: Android lets nobody else start a service that is one, and `adb root` is not always there. */
public class Door extends Activity {
    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        startForegroundService(new Intent(this, Tunnel.class));
        finish();
    }
}
