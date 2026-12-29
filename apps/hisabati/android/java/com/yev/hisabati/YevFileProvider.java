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
        // closure53-d: control characters (incl. NUL from
        // a %00 segment) passed: the Java path kept them
        // while native open/stat truncated at the NUL,
        // resolving a different file than the URI named.
        // YevShareProvider already rejected these; the
        // length cap mirrors its 512-byte path bound.
        boolean bad = name == null || name.length() == 0
            || name.length() > 255
            || name.contains("/") || name.contains("\\")
            || name.equals(".") || name.equals("..");
        if (!bad) {
            for (int i = 0; i < name.length(); i++) {
                char c = name.charAt(i);
                if (c < 32 || c == 127) {
                    bad = true;
                    break;
                }
            }
        }
        if (bad) {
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
        // closure53-d: projection was ignored; a caller
        // asking for SIZE only (or DISPLAY_NAME only)
        // got both columns and index-based readers read
        // the wrong one. Honour the requested columns.
        // closure54-d: an empty projection or one with
        // null columns built a MatrixCursor a reader
        // could not index; fall back to the defaults.
        String[] columns = projection;
        if (columns != null) {
            java.util.ArrayList<String> kept =
                new java.util.ArrayList<String>();
            // closure56-d: dedupe was kept.contains in a
            // loop -- O(n^2) on a caller-supplied
            // projection (a granted caller could hand
            // tens of thousands of columns in one parcel
            // and stall the provider binder thread), and
            // the column count was unbounded. HashSet
            // dedupe, capped far above any real query.
            java.util.HashSet<String> seen =
                new java.util.HashSet<String>();
            for (String column : columns) {
                // closure57-d: once the cap is full every
                // further column is dropped anyway; stop
                // hashing a caller-supplied array that can
                // hold tens of thousands of entries.
                if (kept.size() >= 128) {
                    break;
                }
                // closure55-d: duplicate columns made
                // MatrixCursor throw, crashing the
                // provider query; keep each once.
                if (column != null && seen.add(column)
                        && kept.size() < 128) {
                    kept.add(column);
                }
            }
            columns = kept.isEmpty() ? null
                : kept.toArray(new String[kept.size()]);
        }
        if (columns == null) {
            columns = new String[] {
                OpenableColumns.DISPLAY_NAME,
                OpenableColumns.SIZE};
        }
        MatrixCursor cursor = new MatrixCursor(columns);
        try {
            File file = resolve(uri);
            Object[] row = new Object[columns.length];
            for (int i = 0; i < columns.length; i++) {
                if (OpenableColumns.DISPLAY_NAME
                        .equals(columns[i])) {
                    row[i] = file.getName();
                } else if (OpenableColumns.SIZE
                        .equals(columns[i])) {
                    row[i] = Long.valueOf(file.length());
                }
            }
            cursor.addRow(row);
        } catch (FileNotFoundException e) {
            // Empty cursor: the name does not resolve.
        }
        return cursor;
    }

    @Override
    public String getType(Uri uri) {
        String name = uri.getLastPathSegment();
        // closure61-d: getType bypassed resolve()'s
        // 255-char name cap and lowercased/copied a
        // caller-supplied segment of any length on the
        // provider binder thread.
        if (name == null || name.length() > 255) {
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
    public String[] getStreamTypes(Uri uri,
                                   String mimeTypeFilter) {
        try {
            resolve(uri);
        } catch (FileNotFoundException e) {
            return null;
        }
        return streamTypesFor(getType(uri), mimeTypeFilter);
    }

    // closure65-d: ContentProvider.getStreamTypes
    // defaults to null, and openTypedAssetFile
    // refuses when it returns null -- so a receiver
    // opening the shared file by MIME type (typed
    // open, e.g. image/document handlers) always
    // failed even though openFile/getType work.
    // Advertise the one type this file has when it
    // matches the caller's filter.
    private static String[] streamTypesFor(String mime,
                                           String filter) {
        if (filter == null || "*/*".equals(filter)
                || mime.equalsIgnoreCase(filter)) {
            return new String[] {mime};
        }
        if (filter.endsWith("/*")) {
            String prefix = filter.substring(
                    0, filter.length() - 1);
            if (mime.regionMatches(true, 0, prefix, 0,
                    prefix.length())) {
                return new String[] {mime};
            }
        }
        return null;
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
