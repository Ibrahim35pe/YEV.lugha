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
import java.io.IOException;
import java.util.Locale;

/**
 * Toolchain-internal FileProvider equivalent (stage 11):
 * serves files from the app-private share root
 * (filesDir/share) through content:// URIs so binary
 * attachments can be shared with per-URI grants instead
 * of file:// paths (which Android forbids since API 24).
 *
 * The developer writes only YEV; std/secure_files_adapter
 * computes and validates the share plan (authority, path,
 * grant flags) and this provider enforces the same path
 * rules again at the trust boundary: relative paths only,
 * no traversal segments, and the canonical file must stay
 * inside the share root (symlinks included). The provider
 * is exported=false with grantUriPermissions=true, so a
 * URI is readable only by an app the share intent granted.
 *
 * Read-only: insert/update/delete are refused; openFile
 * accepts only mode "r" (an editable share writes through
 * SAF, not through this provider).
 */
public class YevShareProvider extends ContentProvider {

    static final String SHARE_DIR = "share";

    @Override
    public boolean onCreate() {
        return true;
    }

    private File shareRoot() {
        return new File(getContext().getFilesDir(), SHARE_DIR);
    }

    /**
     * Validate a share-relative path; returns an error
     * name or null when valid. Mirrors
     * sfa_share_path_error in std/secure_files_adapter.yev.
     * Pure and static so it is host-testable.
     */
    public static String sharePathError(String path) {
        if (path == null || path.length() == 0) {
            return "empty share path";
        }
        if (path.length() > 512) {
            return "share path too long";
        }
        if (path.charAt(0) == '/') {
            return "share path must be relative";
        }
        String[] segments = path.split("/", -1);
        for (int i = 0; i < segments.length; i++) {
            String seg = segments[i];
            if (seg.length() == 0) {
                return "empty segment in share path";
            }
            if (seg.equals("..") || seg.equals(".")) {
                return "traversal segment in share path";
            }
            for (int j = 0; j < seg.length(); j++) {
                char c = seg.charAt(j);
                if (c == '\\') {
                    return "backslash in share path";
                }
                if (c < 32 || c == 127) {
                    return "control character in share path";
                }
            }
        }
        return null;
    }

    /** MIME by extension; unknown is octet-stream. Pure. */
    public static String mimeForPath(String path) {
        // closure61-d: getType bypassed sharePathError's
        // 512-char cap; lowercasing copied a caller-
        // supplied path of any length whole.
        if (path == null || path.length() > 513) {
            return "application/octet-stream";
        }
        String lower = path.toLowerCase(Locale.US);
        if (lower.endsWith(".pdf")) {
            return "application/pdf";
        }
        if (lower.endsWith(".png")) {
            return "image/png";
        }
        if (lower.endsWith(".jpg") || lower.endsWith(".jpeg")) {
            return "image/jpeg";
        }
        if (lower.endsWith(".gif")) {
            return "image/gif";
        }
        if (lower.endsWith(".webp")) {
            return "image/webp";
        }
        if (lower.endsWith(".mp4")) {
            return "video/mp4";
        }
        if (lower.endsWith(".mp3")) {
            return "audio/mpeg";
        }
        if (lower.endsWith(".txt")) {
            return "text/plain";
        }
        if (lower.endsWith(".json")) {
            return "application/json";
        }
        if (lower.endsWith(".zip")) {
            return "application/zip";
        }
        // closure64-d: common share types fell through
        // to octet-stream here while YevFileProvider
        // (MimeTypeMap) named them correctly, so the
        // same file previewed through one provider
        // and was refused as unknown through this one.
        if (lower.endsWith(".svg")) {
            return "image/svg+xml";
        }
        if (lower.endsWith(".heic")) {
            return "image/heic";
        }
        if (lower.endsWith(".avif")) {
            return "image/avif";
        }
        if (lower.endsWith(".csv")) {
            return "text/csv";
        }
        if (lower.endsWith(".md")) {
            return "text/markdown";
        }
        if (lower.endsWith(".html")
                || lower.endsWith(".htm")) {
            return "text/html";
        }
        if (lower.endsWith(".wav")) {
            return "audio/wav";
        }
        if (lower.endsWith(".m4a")) {
            return "audio/mp4";
        }
        if (lower.endsWith(".opus")) {
            return "audio/opus";
        }
        if (lower.endsWith(".ogg")) {
            return "audio/ogg";
        }
        if (lower.endsWith(".webm")) {
            return "video/webm";
        }
        if (lower.endsWith(".mov")) {
            return "video/quicktime";
        }
        return "application/octet-stream";
    }

    private File resolve(Uri uri) throws FileNotFoundException {
        String path = uri.getPath();
        if (path == null || path.length() <= 1) {
            throw new FileNotFoundException("empty share uri");
        }
        String relative = path.substring(1);
        String error = sharePathError(relative);
        if (error != null) {
            throw new FileNotFoundException(error);
        }
        try {
            File root = shareRoot().getCanonicalFile();
            File file = new File(root, relative)
                .getCanonicalFile();
            String rootPath = root.getPath();
            if (!file.getPath().equals(rootPath)
                    && !file.getPath().startsWith(
                        rootPath + File.separator)) {
                throw new FileNotFoundException(
                    "share path escapes share root");
            }
            return file;
        } catch (IOException e) {
            throw new FileNotFoundException(
                "cannot resolve share path");
        }
    }

    @Override
    public ParcelFileDescriptor openFile(Uri uri, String mode)
            throws FileNotFoundException {
        if (!"r".equals(mode)) {
            throw new FileNotFoundException(
                "share provider is read-only");
        }
        File file = resolve(uri);
        if (!file.isFile()) {
            throw new FileNotFoundException("not a file");
        }
        return ParcelFileDescriptor.open(
            file, ParcelFileDescriptor.MODE_READ_ONLY);
    }

    @Override
    public Cursor query(Uri uri, String[] projection,
                        String selection,
                        String[] selectionArgs,
                        String sortOrder) {
        // closure53-d: honour the projection (see
        // YevFileProvider): index-based readers asking
        // for one column read the wrong one.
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
            if (file.isFile()) {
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
            }
        } catch (FileNotFoundException e) {
            // Empty cursor: the name is not shared.
        }
        return cursor;
    }

    @Override
    public String getType(Uri uri) {
        String path = uri.getPath();
        if (path == null) {
            return "application/octet-stream";
        }
        return mimeForPath(path);
    }

    @Override
    public String[] getStreamTypes(Uri uri,
                                   String mimeTypeFilter) {
        try {
            if (!resolve(uri).isFile()) {
                return null;
            }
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
        throw new UnsupportedOperationException(
            "share provider is read-only");
    }

    @Override
    public int update(Uri uri, ContentValues values,
                      String selection,
                      String[] selectionArgs) {
        throw new UnsupportedOperationException(
            "share provider is read-only");
    }

    @Override
    public int delete(Uri uri, String selection,
                      String[] selectionArgs) {
        throw new UnsupportedOperationException(
            "share provider is read-only");
    }
}
