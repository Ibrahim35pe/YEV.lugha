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
    // closure52-d: the crash dialog was never dismissed:
    // rotating with it up leaked the window (Activity
    // destroyed with a dialog showing) and the recreated
    // instance stacked a second dialog. proceed() also
    // had no single-shot guard, so a double delivery
    // started YevActivity twice.
    private AlertDialog crashDialog;
    private boolean proceeded;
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
                // closure61-d: the 4096 cap was checked
                // before writing a whole 1024-byte chunk,
                // so up to 5119 bytes were read/copied.
                while (out.size() < 4096
                        && (n = in.read(buf)) > 0) {
                    out.write(buf, 0,
                        Math.min(n, 4096 - out.size()));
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
        if (proceeded) {
            return;
        }
        proceeded = true;
        File marker = new File(getFilesDir(),
                "yev_starting.txt");
        try {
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
        // closure52-d: extras are sender-controlled (this
        // activity is exported); a malformed parcel throws
        // BadParcelableException on getExtras and crashed
        // the launcher before native code ever loaded --
        // the exact failure this activity exists to
        // survive. Unreadable extras are absent extras
        // (same guard as YevActivity.forwardIntent).
        try {
            if (incoming != null
                    && incoming.getExtras() != null) {
                intent.putExtras(incoming.getExtras());
            }
        } catch (RuntimeException e) {
            // Proceed without the extras.
        }
        // closure58-d: only the extras were forwarded.
        // This activity is exported, so an explicit
        // VIEW/SEND intent addressed to it (or a future
        // manifest routing deep links/shares through
        // the crash-report launcher) lost its action,
        // data URI, MIME type and categories here:
        // YevActivity.forwardIntent keys shared text
        // off ACTION_SEND + type and the bridge reads
        // the data URI, so the deep link / share
        // silently vanished. Forward them, plus the
        // URI-grant flags a shared stream needs (not
        // the activity-launch flags, which describe
        // this hop, not the next).
        try {
            if (incoming != null) {
                if (incoming.getAction() != null) {
                    intent.setAction(incoming.getAction());
                }
                intent.setDataAndType(incoming.getData(),
                                      incoming.getType());
                // closure62-d: a shared stream can ride
                // in ClipData (with its URI grant); it
                // was dropped at this hop, so the grant
                // flags forwarded below pointed at
                // nothing.
                if (incoming.getClipData() != null) {
                    intent.setClipData(
                        incoming.getClipData());
                }
                java.util.Set<String> categories =
                        incoming.getCategories();
                if (categories != null) {
                    for (String category : categories) {
                        intent.addCategory(category);
                    }
                }
                intent.addFlags(incoming.getFlags()
                        & (Intent.FLAG_GRANT_READ_URI_PERMISSION
                           | Intent
                               .FLAG_GRANT_WRITE_URI_PERMISSION
                           | Intent
                               .FLAG_GRANT_PERSISTABLE_URI_PERMISSION
                           | Intent
                               .FLAG_GRANT_PREFIX_URI_PERMISSION));
            }
        } catch (RuntimeException e) {
            // Proceed with what was forwarded.
        }
        try {
            startActivity(intent);
        } catch (RuntimeException e) {
            // closure54-d: a launcher that crashes here
            // defeats its own purpose (showing the crash
            // report); finishing is the safe exit.
            // closure60-d: the starting marker written
            // above survived this failure, so the next
            // launch showed a false "died while
            // starting" report for a start that never
            // happened. Clear it; YevActivity never ran.
            truncate(marker);
        }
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
        // closure64-d: this dialog was Arabic in every
        // generated app (the template transform never
        // reached it) -- the one screen meant to be
        // photographed and sent to the developer was
        // unreadable on a non-Arabic phone. Arabic
        // stays for Arabic locales; English otherwise,
        // like the generated notification/share text.
        boolean arabic = "ar".equals(
                java.util.Locale.getDefault().getLanguage());
        StringBuilder message = new StringBuilder();
        message.append(arabic
                ? "التطبيق قفل المرة اللي فاتت.\n\n"
                : "The app closed last time.\n\n");
        if (crash != null) {
            message.append(arabic
                    ? "سبب العطل المسجل:\n"
                    : "Recorded crash reason:\n");
            message.append(crash);
            message.append("\n\n");
        } else if (arabic) {
            message.append("مات أثناء الفتح قبل ما يقدر يسجل ")
                    .append("سببًا (تحميل المكتبة أو بداية ")
                    .append("المحرك).\n\n");
        } else {
            message.append("It died while opening, before ")
                    .append("it could record a reason ")
                    .append("(library load or engine ")
                    .append("startup).\n\n");
        }
        message.append(arabic
                ? "صوّر هذه الشاشة وأرسلها للمطوّر، ثم دوس متابعة."
                : "Screenshot this screen, send it to "
                        + "the developer, then tap Continue.");
        if (isFinishing() || isDestroyed()) {
            // closure54-d: showing a dialog on a finishing
            // activity throws BadTokenException.
            proceed();
            return;
        }
        crashDialog = new AlertDialog.Builder(this)
                .setTitle(arabic ? "تقرير عطل"
                        : "Crash report")
                .setMessage(message.toString())
                .setCancelable(false)
                .setPositiveButton(arabic ? "متابعة"
                        : "Continue",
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

    @Override
    protected void onDestroy() {
        if (crashDialog != null) {
            crashDialog.dismiss();
            crashDialog = null;
        }
        super.onDestroy();
    }
}
