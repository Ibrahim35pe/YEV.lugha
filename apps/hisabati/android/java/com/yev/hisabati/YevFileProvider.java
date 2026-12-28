package com.yev.hisabati;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;

import java.io.File;
import java.io.FileNotFoundException;

/**
 * Binary file sharing without AndroidX (closure stage 10).
 * Serves only plain file names inside the app-private
 * files/share directory, read-only, to holders of a per-URI
 * grant (manifest: exported=false, grantUriPermissions).
 * Path traversal outside the share directory is refused by
 * canonical-path containment, not by string checks alone.
 * The app developer writes only YEV; this is toolchain shim
 * code like YevActivity.
 */
public final class YevFileProvider extends ContentProvider {
    @Override
    public boolean onCreate() {
        return true;
    }

    private File resolve(Uri uri) throws FileNotFoundException {
        String name = uri.getLastPathSegment();
        if (name == null || name.length() == 0
                || name.contains("/") || name.contains("\\")
                || name.equals(".") || name.equals("..")) {
            throw new FileNotFoundException("bad name");
        }
        File dir = new File(getContext().getFilesDir(),
                            "share");
        File file = new File(dir, name);
        try {
            String dirPath = dir.getCanonicalPath();
            String filePath = file.getCanonicalPath();
            if (!filePath.startsWith(dirPath + File.separator)
                    || !file.isFile()) {
                throw new FileNotFoundException(name);
            }
        } catch (java.io.IOException e) {
            throw new FileNotFoundException(name);
        }
        return file;
    }

    @Override
    public ParcelFileDescriptor openFile(Uri uri, String mode)
            throws FileNotFoundException {
        if (!"r".equals(mode)) {
            throw new FileNotFoundException(
                "read-only provider");
        }
        return ParcelFileDescriptor.open(resolve(uri),
            ParcelFileDescriptor.MODE_READ_ONLY);
    }

    @Override
    public Cursor query(Uri uri, String[] projection,
                        String selection,
                        String[] selectionArgs,
                        String sortOrder) {
        MatrixCursor cursor = new MatrixCursor(
            new String[] {OpenableColumns.DISPLAY_NAME,
                          OpenableColumns.SIZE});
        try {
            File file = resolve(uri);
            cursor.addRow(new Object[] {file.getName(),
                                        file.length()});
        } catch (FileNotFoundException e) {
            // Empty cursor: the name does not resolve.
        }
        return cursor;
    }

    @Override
    public String getType(Uri uri) {
        String name = uri.getLastPathSegment();
        if (name == null) {
            return "application/octet-stream";
        }
        int dot = name.lastIndexOf('.');
        String ext = dot >= 0
            ? name.substring(dot + 1).toLowerCase(
                java.util.Locale.ROOT)
            : "";
        String mime = android.webkit.MimeTypeMap
            .getSingleton().getMimeTypeFromExtension(ext);
        return mime != null ? mime
            : "application/octet-stream";
    }

    @Override
    public Uri insert(Uri uri, ContentValues values) {
        throw new UnsupportedOperationException("read-only");
    }

    @Override
    public int delete(Uri uri, String selection,
                      String[] selectionArgs) {
        throw new UnsupportedOperationException("read-only");
    }

    @Override
    public int update(Uri uri, ContentValues values,
                      String selection,
                      String[] selectionArgs) {
        throw new UnsupportedOperationException("read-only");
    }
}
