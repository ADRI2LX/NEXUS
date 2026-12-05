package org.nexus.local;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.KeyguardManager;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.hardware.biometrics.BiometricManager;
import android.hardware.biometrics.BiometricPrompt;
import android.os.Build;
import android.os.Bundle;
import android.os.CancellationSignal;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.view.inputmethod.InputMethodManager;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;
import java.util.ArrayList;
import java.util.Locale;
import java.util.WeakHashMap;

/** Optional device-owner interface gate; not authorization of cryptographic keys. */
abstract class PrivateActivity extends Activity {
    private static final String PREF="nexus-local-auth";
    static final int AUTH_REQUEST=6107;
    private LocalAuthState gate;
    private SharedPreferences prefs;
    private FrameLayout container;
    private View content;
    private LinearLayout shield;
    private TextView message;
    private Button unlock;
    private boolean resumed;
    private long credentialToken;
    private CancellationSignal biometric;
    private final WeakHashMap<AlertDialog,Boolean> dialogs=new WeakHashMap<>();
    private final ArrayList<Runnable> deferred=new ArrayList<>();
    private String local(String en,String fr){return Locale.getDefault().getLanguage().equals("fr")?fr:en;}
    @Override public void onCreate(Bundle saved){
        super.onCreate(saved);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        prefs=getSharedPreferences(PREF,MODE_PRIVATE);
        gate=new LocalAuthState(prefs.getBoolean("enabled",false));
    }
    final boolean localAuthEnabled(){return gate.enabled();}
    final boolean locallyLocked(){return gate.locked();}
    private KeyguardManager keyguard(){return (KeyguardManager)getSystemService(KEYGUARD_SERVICE);}
    final boolean configureLocalAuth(boolean enabled){
        if(gate.locked())return false;
        KeyguardManager manager=keyguard();
        if(enabled&&(manager==null||!manager.isDeviceSecure()))return false;
        if(!prefs.edit().putBoolean("enabled",enabled).commit())return false;
        cancelAuthentication();
        gate.setEnabled(enabled);
        render();
        return true;
    }
    final void lockLocalNow(){
        if(!gate.enabled())return;
        cancelAuthentication();gate.lock();render();
    }
    final void registerPrivateDialog(AlertDialog dialog){
        dialogs.put(dialog,Boolean.TRUE);
        dialog.setOnShowListener(d->{
            if(gate.enabled()&&(!resumed||gate.locked())){
                if(dialog.getWindow()!=null)dialog.getWindow().getDecorView().setVisibility(View.INVISIBLE);
                dialog.dismiss();
            }
        });
    }
    private void dismissDialogs(){
        for(AlertDialog dialog:new ArrayList<>(dialogs.keySet()))if(dialog!=null&&dialog.isShowing())dialog.dismiss();
    }
    @Override public void setContentView(View view){
        content=view;
        container=new FrameLayout(this);
        container.setSaveFromParentEnabled(false);
        container.addView(view,new FrameLayout.LayoutParams(-1,-1));
        shield=null;
        super.setContentView(container);
        render();
    }
    private void render(){
        if(container==null||gate==null)return;
        boolean hide=gate.enabled()&&(!resumed||gate.locked());
        if(hide){
            dismissDialogs();
            View focused=getCurrentFocus();
            if(focused!=null){
                InputMethodManager keyboard=(InputMethodManager)getSystemService(INPUT_METHOD_SERVICE);
                if(keyboard!=null)keyboard.hideSoftInputFromWindow(focused.getWindowToken(),0);
                focused.clearFocus();
            }
            content.setVisibility(View.INVISIBLE);
            content.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
            if(shield==null){
                shield=new LinearLayout(this);shield.setOrientation(LinearLayout.VERTICAL);
                shield.setGravity(Gravity.CENTER);shield.setPadding(32,32,32,32);
                shield.setBackgroundColor(0xff202b24);shield.setClickable(true);
                shield.setFocusableInTouchMode(true);shield.setSaveFromParentEnabled(false);
                TextView title=new TextView(this);title.setText("NEXUS");title.setTextColor(0xffe8f2e9);
                title.setTextSize(32);title.setGravity(Gravity.CENTER);shield.addView(title);
                message=new TextView(this);message.setTextColor(0xffc9d9cd);message.setGravity(Gravity.CENTER);
                message.setPadding(0,24,0,24);shield.addView(message);
                unlock=new Button(this);unlock.setText(local("Unlock","Déverrouiller"));
                unlock.setOnClickListener(v->authenticate());
                shield.addView(unlock);
                container.addView(shield,new FrameLayout.LayoutParams(-1,-1));
            }
            message.setText(local("Private workspace locked","Espace privé verrouillé"));
            unlock.setVisibility(resumed?View.VISIBLE:View.INVISIBLE);
            unlock.setEnabled(!gate.pending());
            shield.setVisibility(View.VISIBLE);shield.requestFocus();
        }else{
            if(shield!=null)shield.setVisibility(View.GONE);
            content.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_AUTO);
            content.setVisibility(View.VISIBLE);
        }
    }
    private void cancelAuthentication(){
        credentialToken=0;
        CancellationSignal signal=biometric;biometric=null;
        if(signal!=null)signal.cancel();
        gate.lock();
    }
    private void authenticate(){
        if(!resumed||!gate.locked()||gate.pending())return;
        KeyguardManager manager=keyguard();
        if(manager==null||!manager.isDeviceSecure()){
            message.setText(local("Set a device PIN, pattern or password to unlock.","Configurez un code, schéma ou mot de passe système."));
            return;
        }
        long token=gate.begin();if(token==0)return;
        render();
        try{
            if(Build.VERSION.SDK_INT>=30){
                CancellationSignal signal=new CancellationSignal();biometric=signal;
                BiometricPrompt prompt=new BiometricPrompt.Builder(this)
                    .setTitle("NEXUS")
                    .setSubtitle(local("Unlock private workspace","Déverrouiller l’espace privé"))
                    .setAllowedAuthenticators(BiometricManager.Authenticators.BIOMETRIC_STRONG|BiometricManager.Authenticators.DEVICE_CREDENTIAL)
                    .build();
                prompt.authenticate(signal,getMainExecutor(),new BiometricPrompt.AuthenticationCallback(){
                    @Override public void onAuthenticationSucceeded(BiometricPrompt.AuthenticationResult result){
                        if(biometric!=signal)return;
                        biometric=null;complete(token,true);
                    }
                    @Override public void onAuthenticationError(int code,CharSequence error){
                        if(biometric!=signal)return;
                        biometric=null;complete(token,false);
                    }
                });
            }else{
                Intent challenge=manager.createConfirmDeviceCredentialIntent("NEXUS",local("Unlock private workspace","Déverrouiller l’espace privé"));
                if(challenge==null){complete(token,false);return;}
                credentialToken=token;startActivityForResult(challenge,AUTH_REQUEST);
            }
        }catch(RuntimeException e){biometric=null;credentialToken=0;complete(token,false);}
    }
    private void complete(long token,boolean success){
        boolean accepted=gate.finish(token,success);
        render();
        if(!accepted&&gate.locked()&&message!=null)
            message.setText(local("Authentication not confirmed. Try again.","Authentification non confirmée. Réessayez."));
        deliverDeferred();
    }
    final void afterLocalAuthentication(Runnable task){
        if(gate.locked()||(gate.enabled()&&!resumed)){deferred.add(task);return;}
        task.run();
    }
    private void deliverDeferred(){
        if(!resumed||gate.locked())return;
        while(!deferred.isEmpty()&&!gate.locked()&&resumed)deferred.remove(0).run();
    }
    @Override protected void onResume(){
        super.onResume();resumed=true;
        boolean enabled=prefs.getBoolean("enabled",false);
        if(enabled!=gate.enabled()){cancelAuthentication();gate.setEnabled(enabled);}
        render();deliverDeferred();
    }
    @Override protected void onPause(){
        resumed=false;render();super.onPause();
    }
    @Override protected void onStop(){
        // The older system credential activity is allowed to return its result.
        // A biometric request is cancelled if this activity really stops.
        if(gate.enabled()&&credentialToken==0){cancelAuthentication();render();}
        super.onStop();
    }
    @Override protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        if(request==AUTH_REQUEST){
            long token=credentialToken;credentialToken=0;
            if(token!=0)complete(token,result==RESULT_OK);
        }
    }
    @Override public void onBackPressed(){
        if(gate.locked())finish();else super.onBackPressed();
    }
    @Override protected void onDestroy(){
        cancelAuthentication();deferred.clear();dismissDialogs();
        super.onDestroy();
    }
}
