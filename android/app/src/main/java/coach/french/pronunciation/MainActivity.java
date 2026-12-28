package coach.french.pronunciation;

import android.Manifest;
import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Insets;
import android.os.Build;
import android.os.Bundle;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.view.WindowInsets;
import android.webkit.PermissionRequest;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.TextView;

import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.util.Arrays;

/** Shows the pages of the app. Python, inside the same app, serves them and checks the recordings: see start.py. */
public class MainActivity extends Activity {
    private static final int MICROPHONE = 1;
    private static String address; // of the pages. Python runs until Android ends the app, also without this window.

    private WebView web;
    private TextView message;
    private PermissionRequest question; // of the page, while Android asks for the microphone

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        web = new WebView(this);
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setDomStorageEnabled(true); // the progress
        web.getSettings().setMediaPlaybackRequiresUserGesture(false); // the voice needs a moment after a press on Listen
        web.setWebViewClient(new Links());
        web.setWebChromeClient(new Microphone());
        web.setVisibility(View.INVISIBLE);

        message = new TextView(this);
        message.setGravity(Gravity.CENTER);
        message.setTextSize(18);
        message.setPadding(64, 64, 64, 64);
        message.setText(R.string.starting);

        FrameLayout both = new FrameLayout(this);
        both.addView(web);
        both.addView(message);
        setContentView(both);
        if (Build.VERSION.SDK_INT >= 30) { // keep the page clear of the system bars and the keyboard
            getWindow().setDecorFitsSystemWindows(false);
            both.setOnApplyWindowInsetsListener((view, insets) -> {
                Insets used = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout()
                        | WindowInsets.Type.ime());
                view.setPadding(used.left, used.top, used.right, used.bottom);
                return WindowInsets.CONSUMED;
            });
        }
        if (Build.VERSION.SDK_INT >= 33) {
            getOnBackInvokedDispatcher().registerOnBackInvokedCallback(0, this::goBack);
        }
        new Thread(this::start).start();
    }

    private void start() {
        try {
            String ready = serve(this);
            runOnUiThread(() -> {
                message.setVisibility(View.GONE);
                web.setVisibility(View.VISIBLE);
                web.loadUrl(ready);
            });
        } catch (Exception error) {
            Log.e("Coach", "The app could not start", error);
            runOnUiThread(() -> message.setText(getString(R.string.failed, error)));
        }
    }

    private static synchronized String serve(Activity activity) throws Exception {
        if (address == null) {
            File models = copyModels(activity);
            if (!Python.isStarted()) Python.start(new AndroidPlatform(activity.getApplicationContext()));
            address = Python.getInstance().getModule("start").callAttr("serve", models.getPath()).toString();
        }
        return address;
    }

    /** ONNX Runtime needs real files. They are copied once after every installation and update. */
    private static File copyModels(Activity activity) throws IOException, PackageManager.NameNotFoundException {
        long installed = activity.getPackageManager().getPackageInfo(activity.getPackageName(), 0).lastUpdateTime;
        File all = new File(activity.getNoBackupFilesDir(), "models");
        File models = new File(all, String.valueOf(installed));
        if (models.exists()) return models;
        File unfinished = new File(all, "unfinished");
        for (File folder : filesIn(all)) {
            for (File file : filesIn(folder)) Files.delete(file.toPath());
            Files.delete(folder.toPath());
        }
        Files.createDirectories(unfinished.toPath());
        for (String name : activity.getAssets().list("models")) {
            try (InputStream file = activity.getAssets().open("models/" + name)) {
                Files.copy(file, new File(unfinished, name).toPath(), StandardCopyOption.REPLACE_EXISTING);
            }
        }
        Files.move(unfinished.toPath(), models.toPath());
        return models;
    }

    private static File[] filesIn(File folder) {
        File[] files = folder.listFiles();
        return files == null ? new File[0] : files;
    }

    private void goBack() {
        if (web.canGoBack()) web.goBack();
        else finish();
    }

    @Override
    @SuppressWarnings("deprecation")
    public void onBackPressed() { // before Android 13
        goBack();
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(code, permissions, results);
        if (code != MICROPHONE || question == null) return;
        if (results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED) question.grant(question.getResources());
        else question.deny();
        question = null;
    }

    @Override
    protected void onDestroy() {
        web.destroy();
        super.onDestroy();
    }

    /** The page asks for the microphone, and Android asks the learner the first time. */
    private class Microphone extends WebChromeClient {
        @Override
        public void onPermissionRequest(PermissionRequest request) {
            boolean ours = address != null && (request.getOrigin() + "/").startsWith(address);
            boolean audio = Arrays.equals(request.getResources(), new String[] {PermissionRequest.RESOURCE_AUDIO_CAPTURE});
            if (!ours || !audio) {
                request.deny();
            } else if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
                request.grant(request.getResources());
            } else {
                question = request;
                requestPermissions(new String[] {Manifest.permission.RECORD_AUDIO}, MICROPHONE);
            }
        }

        @Override
        public void onPermissionRequestCanceled(PermissionRequest request) {
            question = null;
        }
    }

    /** The links to other sites open in the browser. */
    private class Links extends WebViewClient {
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            if (request.getUrl().toString().startsWith(address)) return false;
            try {
                startActivity(new Intent(Intent.ACTION_VIEW, request.getUrl()));
            } catch (ActivityNotFoundException nothingToOpenItWith) {
                Log.w("Coach", "No browser");
            }
            return true;
        }

        /** Android took the memory of the page. Without this, the whole app would end too. */
        @Override
        public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
            recreate();
            return true;
        }
    }
}
