package org.nexus.local;

import android.app.Activity;
import android.graphics.Color;
import android.os.Bundle;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.CookieManager;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;
import java.io.ByteArrayInputStream;
import java.nio.charset.StandardCharsets;
import java.util.Collections;

public final class MainActivity extends Activity {
    private WebView browser;
    private TextView status;
    private static final int BG=Color.rgb(13,19,28);
    private static final int TEXT=Color.rgb(233,240,247);
    private static final int ACCENT=Color.rgb(121,223,190);

    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        LinearLayout root=new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(BG);
        root.setFitsSystemWindows(true);
        int pad=(int)(12*getResources().getDisplayMetrics().density);
        LinearLayout header=new LinearLayout(this);
        header.setOrientation(LinearLayout.VERTICAL);
        header.setPadding(pad,pad,pad,pad);
        TextView title=new TextView(this);
        title.setText("NEXUS  /  LOCAL");
        title.setTextSize(22);
        title.setTextColor(ACCENT);
        header.addView(title);
        status=new TextView(this);
        status.setTextColor(TEXT);
        status.setText("Start NEXUS in Termux first, then connect.");
        header.addView(status);
        LinearLayout actions=new LinearLayout(this);
        addButton(actions,"Home",v->openHome());
        addButton(actions,"Back",v->{if(browser.canGoBack()) browser.goBack();});
        addButton(actions,"Reload",v->{String u=browser.getUrl(); if(LocalUrl.allowed(u)) browser.reload(); else openHome();});
        header.addView(actions);
        root.addView(header);
        browser=new WebView(this);
        browser.setBackgroundColor(BG);
        WebSettings s=browser.getSettings();
        s.setJavaScriptEnabled(false);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setDomStorageEnabled(false);
        s.setGeolocationEnabled(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        s.setSupportMultipleWindows(false);
        s.setCacheMode(WebSettings.LOAD_NO_CACHE);
        CookieManager.getInstance().setAcceptCookie(false);
        browser.setWebViewClient(new WebViewClient(){
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request){
                boolean blocked=!LocalUrl.allowed(request.getUrl().toString());
                if(blocked) Toast.makeText(MainActivity.this,"External navigation blocked",Toast.LENGTH_SHORT).show();
                return blocked;
            }
            @Override public WebResourceResponse shouldInterceptRequest(WebView view,WebResourceRequest request){
                if(LocalUrl.allowed(request.getUrl().toString())) return null;
                return new WebResourceResponse("text/plain","UTF-8",403,"Forbidden",Collections.emptyMap(),
                    new ByteArrayInputStream("Local access only".getBytes(StandardCharsets.UTF_8)));
            }
            @Override public void onReceivedError(WebView view,WebResourceRequest request,WebResourceError error){
                if(request.isForMainFrame()) status.setText("Local server unavailable. Start tools/start_local.py in Termux, then Reload.");
            }
            @Override public void onPageStarted(WebView view,String url,android.graphics.Bitmap favicon){
                status.setText("Local workspace · 127.0.0.1:8080");
            }
        });
        root.addView(browser,new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,0,1));
        setContentView(root);
        openHome();
    }
    private void addButton(LinearLayout row,String title,View.OnClickListener listener){
        Button button=new Button(this);
        button.setText(title);
        button.setOnClickListener(listener);
        row.addView(button,new LinearLayout.LayoutParams(0,ViewGroup.LayoutParams.WRAP_CONTENT,1));
    }
    private void openHome(){browser.loadUrl(LocalUrl.HOME);}
    @Override protected void onDestroy(){
        if(browser!=null){
            browser.stopLoading();
            if(browser.getParent() instanceof ViewGroup) ((ViewGroup)browser.getParent()).removeView(browser);
            browser.destroy();
        }
        super.onDestroy();
    }
}
