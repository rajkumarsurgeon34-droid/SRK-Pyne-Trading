package com.srk.pyne;

import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.os.Bundle;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

/**
 * SRK Pyne Trading for Android.
 * The 449 strategies run on the SRK Pyne Trading engine (Windows app on your laptop, or a hosted server);
 * this app connects to it over Wi-Fi / internet and shows the full dashboard.
 */
public class MainActivity extends Activity {
    private static final int FILE_REQ = 41;
    private WebView web;
    private SharedPreferences prefs;
    private ValueCallback<Uri[]> fileCallback;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        prefs = getSharedPreferences("srk_pyne", MODE_PRIVATE);
        web = new WebView(this);
        setContentView(web);

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(true);
        s.setLoadWithOverviewMode(true);
        s.setUseWideViewPort(true);
        s.setTextZoom(100);
        web.setBackgroundColor(0xFF0B1220);
        web.addJavascriptInterface(new Bridge(), "SRKAndroid");

        web.setWebViewClient(new WebViewClient() {
            @Override
            public void onReceivedError(WebView view, WebResourceRequest req, WebResourceError err) {
                if (req.isForMainFrame()) {
                    view.loadUrl("file:///android_asset/connect.html?error=1");
                }
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest req) {
                String server = prefs.getString("server", "");
                String url = req.getUrl().toString();
                if (url.startsWith("file:///android_asset/") || (!server.isEmpty() && url.startsWith(server))) {
                    return false;
                }
                startActivity(new Intent(Intent.ACTION_VIEW, req.getUrl()));   // TradingView etc. in browser
                return true;
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> cb, FileChooserParams p) {
                fileCallback = cb;
                Intent i = new Intent(Intent.ACTION_GET_CONTENT);
                i.addCategory(Intent.CATEGORY_OPENABLE);
                i.setType("*/*");
                startActivityForResult(Intent.createChooser(i, "Choose CSV"), FILE_REQ);
                return true;
            }
        });

        if (state != null) {
            web.restoreState(state);
        } else {
            openDashboard();
        }
    }

    private void openDashboard() {
        String server = prefs.getString("server", "");
        if (server.isEmpty()) {
            web.loadUrl("file:///android_asset/connect.html");
        } else {
            web.loadUrl(server + "/#pin=" + Uri.encode(prefs.getString("pin", "")));
        }
    }

    @Override
    protected void onActivityResult(int req, int res, Intent data) {
        if (req == FILE_REQ && fileCallback != null) {
            Uri[] result = (res == RESULT_OK && data != null && data.getData() != null)
                    ? new Uri[]{data.getData()} : null;
            fileCallback.onReceiveValue(result);
            fileCallback = null;
        }
        super.onActivityResult(req, res, data);
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        web.saveState(out);
    }

    @Override
    public void onBackPressed() {
        if (web.canGoBack()) web.goBack();
        else super.onBackPressed();
    }

    private class Bridge {
        @JavascriptInterface
        public String getServer() { return prefs.getString("server", ""); }

        @JavascriptInterface
        public String getPin() { return prefs.getString("pin", ""); }

        @JavascriptInterface
        public void connect(String server, String pin) {
            String clean = server.trim().replaceAll("/+$", "");
            if (!clean.startsWith("http")) clean = "http://" + clean;
            prefs.edit().putString("server", clean).putString("pin", pin.trim()).apply();
            runOnUiThread(MainActivity.this::openDashboard);
        }

        @JavascriptInterface
        public void changeServer() {
            runOnUiThread(() -> web.loadUrl("file:///android_asset/connect.html"));
        }
    }
}
