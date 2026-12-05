package org.nexus.local;

import android.app.Activity;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.content.res.Configuration;
import android.os.Build;
import android.view.WindowInsets;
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

public final class MainActivity extends PrivateActivity {
    private WebView browser;
    private TextView status;
    private int BG,TEXT,ACCENT,PANEL,LINE,MUTED;
    private String tr(String en,String fr){return java.util.Locale.getDefault().getLanguage().equals("fr")?fr:en;}
    private int dp(int n){return Math.round(n*getResources().getDisplayMetrics().density);}

    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        getWindow().addFlags(android.view.WindowManager.LayoutParams.FLAG_SECURE);
        boolean dark=(getResources().getConfiguration().uiMode&Configuration.UI_MODE_NIGHT_MASK)==Configuration.UI_MODE_NIGHT_YES;
        BG=dark?0xff1b201e:0xfff5f3ed;TEXT=dark?0xfff0eee5:0xff252c29;ACCENT=dark?0xffa9ceb2:0xff315d4b;PANEL=dark?0xff242b27:0xfffffefa;LINE=dark?0xff39423b:0xffdddcd2;MUTED=dark?0xffaab5a9:0xff626b64;
        LinearLayout root=new LinearLayout(this);
        root.setSaveFromParentEnabled(false);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(BG);
        if(Build.VERSION.SDK_INT>=35){root.setOnApplyWindowInsetsListener((v,insets)->{android.graphics.Insets bars=insets.getInsets(WindowInsets.Type.systemBars()|WindowInsets.Type.displayCutout());v.setPadding(bars.left,bars.top,bars.right,bars.bottom);return insets;});}else root.setFitsSystemWindows(true);
        int pad=(int)(12*getResources().getDisplayMetrics().density);
        LinearLayout header=new LinearLayout(this);
        header.setOrientation(LinearLayout.VERTICAL);
        header.setPadding(pad,pad,pad,pad);
        TextView title=new TextView(this);
        title.setText(tr("Nexus / Workspace","Nexus / Espace de travail"));
        title.setTypeface(Typeface.create("serif",Typeface.NORMAL));
        title.setTextSize(22);
        title.setTextColor(ACCENT);
        header.addView(title);
        status=new TextView(this);
        status.setTextColor(MUTED);
        status.setText(tr("Connecting to the local engine…","Connexion au moteur local…"));
        header.addView(status);
        LinearLayout actions=new LinearLayout(this);
        addButton(actions,tr("Home","Accueil"),v->openHome());
        addButton(actions,tr("Back","Retour"),v->{if(browser.canGoBack()) browser.goBack();});
        addButton(actions,tr("Reload","Actualiser"),v->{String u=browser.getUrl(); if(LocalUrl.allowed(u)) browser.reload(); else openHome();});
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
                if(request.isForMainFrame()) status.setText(tr("Local engine unavailable. Start tools/start_local.py in Termux, then reload.","Moteur indisponible. Lancez tools/start_local.py dans Termux, puis actualisez."));
            }
            @Override public void onPageStarted(WebView view,String url,android.graphics.Bitmap favicon){
                status.setText(tr("Local workspace · 127.0.0.1:8080","Espace local · 127.0.0.1:8080"));
            }
        });
        root.addView(browser,new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,0,1));
        setContentView(root);
        root.requestApplyInsets();
        openHome();
    }
    private void addButton(LinearLayout row,String title,View.OnClickListener listener){
        Button button=new Button(this);
        button.setText(title);button.setAllCaps(false);button.setTextColor(ACCENT);button.setMinHeight(dp(48));
        GradientDrawable d=new GradientDrawable();d.setColor(PANEL);d.setCornerRadius(dp(8));d.setStroke(dp(1),LINE);button.setBackground(d);
        button.setOnClickListener(listener);
        LinearLayout.LayoutParams params=new LinearLayout.LayoutParams(0,ViewGroup.LayoutParams.WRAP_CONTENT,1);params.setMargins(dp(3),dp(6),dp(3),0);row.addView(button,params);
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
