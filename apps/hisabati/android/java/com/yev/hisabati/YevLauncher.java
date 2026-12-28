package com.yev.hisabati;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.DialogInterface;
import android.content.Intent;
import android.os.Bundle;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;

/**
 * Pure-Java launcher (closure44). It loads NO native code.
 *
 * Why it exists: the crash self-report used to render inside
 * the YEV app on the next launch, through the exact startup
 * path that crashed. A deterministic early crash therefore
 * never showed its own report. This activity runs first,
 * reads <files>/yev_crash.txt (written by the native signal
 * handler / Java uncaught handler) and the starting marker,
 * and shows the reason in a plain Android dialog before any
 * native library is loaded.
 *
 * Marker protocol: before starting YevActivity we write
 * yev_starting.txt; the bridge deletes it after the first
 * posted frame. Marker still present on the next launch with
 * no crash record means the process died during load/early
 * native startup (or was killed) before any handler could
 * record a signal.
 */
public class YevLauncher extends Activity {
    private String readFile(File file) {
        try {
            if (!file.exists() || file.length() == 0) {
                return null;
            }
            FileInputStream in = new FileInputStream(file);
            try {
                ByteArrayOutputStream out =
                        new ByteArrayOutputStream();
                byte[] buf = new byte[1024];
                int n;
                while ((n = in.read(buf)) > 0
                        && out.size() < 4096) {
                    out.write(buf, 0, n);
                }
                String text = out.toString("UTF-8").trim();
                return text.isEmpty() ? null : text;
            } finally {
                in.close();
            }
        } catch (Throwable ignored) {
            return null;
        }
    }

    private void truncate(File file) {
        try {
            FileOutputStream out = new FileOutputStream(file);
            try {
                out.getFD().sync();
            } finally {
                out.close();
            }
        } catch (Throwable ignored) {
            // Best effort: proceeding matters more.
        }
    }

    private void proceed() {
        try {
            File marker = new File(getFilesDir(),
                    "yev_starting.txt");
            FileOutputStream out = new FileOutputStream(marker);
            try {
                out.write("starting\n".getBytes("UTF-8"));
                out.getFD().sync();
            } finally {
                out.close();
            }
        } catch (Throwable ignored) {
            // Marker is diagnostic only.
        }
        Intent intent = new Intent(this, YevActivity.class);
        Intent incoming = getIntent();
        if (incoming != null && incoming.getExtras() != null) {
            intent.putExtras(incoming.getExtras());
        }
        startActivity(intent);
        finish();
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        File crashFile = new File(getFilesDir(),
                "yev_crash.txt");
        File markerFile = new File(getFilesDir(),
                "yev_starting.txt");
        String crash = readFile(crashFile);
        boolean diedStarting = markerFile.exists()
                && markerFile.length() > 0;
        if (crash == null && !diedStarting) {
            proceed();
            return;
        }
        StringBuilder message = new StringBuilder();
        message.append("التطبيق قفل المرة اللي فاتت.\n\n");
        if (crash != null) {
            message.append("سبب العطل المسجل:\n");
            message.append(crash);
            message.append("\n\n");
        } else {
            message.append("مات أثناء الفتح قبل ما يقدر يسجل ")
                    .append("سببًا (تحميل المكتبة أو بداية ")
                    .append("المحرك).\n\n");
        }
        message.append("صوّر هذه الشاشة وأرسلها للمطوّر، ")
                .append("ثم دوس متابعة.");
        new AlertDialog.Builder(this)
                .setTitle("تقرير عطل")
                .setMessage(message.toString())
                .setCancelable(false)
                .setPositiveButton("متابعة",
                        new DialogInterface.OnClickListener() {
                            @Override
                            public void onClick(
                                    DialogInterface dialog,
                                    int which) {
                                truncate(crashFile);
                                truncate(markerFile);
                                proceed();
                            }
                        })
                .show();
    }
}
