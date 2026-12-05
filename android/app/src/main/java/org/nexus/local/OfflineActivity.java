package org.nexus.local;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.RippleDrawable;
import android.content.res.ColorStateList;
import android.view.Gravity;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.content.Context;
import android.graphics.drawable.GradientDrawable;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.os.Build;
import android.util.Log;
import android.os.Bundle;
import android.text.InputFilter;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;

public final class OfflineActivity extends PrivateActivity {
    private DraftStore store;
    // Instance-scoped seam for lifecycle tests; production always uses Keystore.
    PrivateUiState.Codec uiStateCodec=PrivateUiState.DEVICE;
    private boolean deviceRecoveryBusy;
    private LinearLayout root,results;
    private EditText query;
    private String pendingExport;
    private static final int EXPORT=41, IMPORT=42, BACKUP=43, RESTORE=44, CAPSULE=45, BUNDLE_IMPORT=46, BUNDLE_EXPORT=47, TRANSFER_PROFILE=48, SENDER_PROFILE=49, ENCRYPTED_RESTORE=50, UPDATE_PACKAGE=51, LEARNING_PLAN=52, AUTHOR_RESTORE=53;
    private String pendingUpdateManifest,pendingUpdateSigner,pendingUpdateVersion;
    private String selectedForSend;
    private boolean selectedBranchForSend;
    private byte[] pendingSignedBundle;
    private int pad;
    private LinearLayout frame;
    private boolean editing;
    private EditText editorTitle,editorBody;
    private long editorId;
    private String initialTitle="",initialBody="";
    private String lastQuery="";
    private int pageOffset;
    private boolean alphabetical;
    private static final int PAGE_SIZE=20;
    private int BG,PANEL,LINE,INK,MUTED,ACCENT,ONACCENT,SOFT,AI;
    private void palette(){
        boolean dark=(getResources().getConfiguration().uiMode & android.content.res.Configuration.UI_MODE_NIGHT_MASK)==android.content.res.Configuration.UI_MODE_NIGHT_YES;
        BG=dark?0xff1b201e:0xfff5f3ed; PANEL=dark?0xff242b27:0xfffffefa; LINE=dark?0xff39423b:0xffdddcd2; INK=dark?0xfff0eee5:0xff252c29; MUTED=dark?0xffaab5a9:0xff626b64; ACCENT=dark?0xffa9ceb2:0xff315d4b; ONACCENT=dark?0xff202b22:0xfffffefa; SOFT=dark?0xff303f34:0xffe5ece2; AI=dark?0xffc5b7e8:0xff64558e;
        getWindow().setStatusBarColor(BG);getWindow().setNavigationBarColor(BG);
        getWindow().getDecorView().setSystemUiVisibility(dark?0:android.view.View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR|android.view.View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
    }
    private boolean french(){return java.util.Locale.getDefault().getLanguage().equals("fr");}
    private String tr(String en,String fr){return french()?fr:en;}
    private int dp(int n){return (int)(n*getResources().getDisplayMetrics().density+0.5f);}
    private GradientDrawable background(int color,int radius){GradientDrawable d=new GradientDrawable();d.setColor(color);d.setCornerRadius(dp(radius));return d;}
    private void diagnostic(String action,RuntimeException e){Log.e("NEXUS",action+": "+e.getClass().getSimpleName());}
    @Override public void onCreate(Bundle saved){
        super.onCreate(saved);
        getWindow().addFlags(android.view.WindowManager.LayoutParams.FLAG_SECURE);
        boolean lost=saved!=null&&saved.getBoolean(PrivateUiState.LOST);
        if(saved!=null){
            byte[] sealed=saved.getByteArray(PrivateUiState.SEALED);
            if(sealed!=null){
                try{saved=uiStateCodec.open(sealed);}
                catch(Exception e){saved=null;lost=true;}
            }else{
                // Do not consume legacy plaintext state from an older build.
                lost=lost||saved.getBoolean("editing")||saved.getString("export")!=null;
                saved=null;
            }
        }
        palette();
        store=new DraftStore(this);
        pad=(int)(12*getResources().getDisplayMetrics().density);
        if(lost)Toast.makeText(this,tr("Private editing state unavailable; saved drafts are unchanged.","État privé de l’éditeur indisponible ; les documents enregistrés sont inchangés."),Toast.LENGTH_LONG).show();
        if(saved!=null){
            pendingExport=saved.getString("export");
            lastQuery=saved.getString("query","");pageOffset=saved.getInt("pageOffset");alphabetical=saved.getBoolean("alphabetical");
            if(saved.getBoolean("editing")){
                long id=saved.getLong("editorId");
                try{
                    DraftStore.Draft draft=id==0?null:store.find(id);
                    edit(draft,saved.getString("body",""));
                    editorTitle.setText(saved.getString("title",""));
                    editorBody.setText(saved.getString("body",""));
                    initialTitle=saved.getString("initialTitle","");
                    initialBody=saved.getString("initialBody","");
                    if(id!=0&&draft==null){
                        initialTitle="";initialBody="";
                        Toast.makeText(this,tr("Original missing; recovered as a new draft","Original absent ; texte récupéré comme nouveau brouillon"),Toast.LENGTH_LONG).show();
                    }
                    return;
                }catch(RuntimeException e){diagnostic("Restore editor",e);}
            }
        }
        home();
    }
    private LinearLayout column(){
        LinearLayout box=new LinearLayout(this);box.setOrientation(LinearLayout.VERTICAL);box.setPadding(pad,pad,pad,pad);return box;
    }
    private GradientDrawable surface(int color,int radius,int stroke){
        GradientDrawable d=background(color,radius);if(stroke!=0)d.setStroke(dp(1),stroke);return d;
    }
    private LinearLayout row(LinearLayout parent){
        LinearLayout r=new LinearLayout(this);r.setOrientation(LinearLayout.HORIZONTAL);r.setGravity(Gravity.CENTER_VERTICAL);parent.addView(r,new LinearLayout.LayoutParams(-1,-2));return r;
    }
    private LinearLayout card(LinearLayout parent){
        LinearLayout c=column();c.setPadding(dp(16),dp(14),dp(16),dp(14));c.setBackground(surface(PANEL,10,LINE));
        LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(-1,-2);p.setMargins(0,dp(6),0,dp(10));parent.addView(c,p);return c;
    }
    private TextView label(LinearLayout parent,String value,int size,int color,boolean bold){
        TextView t=new TextView(this);t.setText(value);t.setTextSize(size);t.setTextColor(color);if(bold)t.setTypeface(null,Typeface.BOLD);
        t.setPadding(0,dp(3),0,dp(3));parent.addView(t,new LinearLayout.LayoutParams(-1,-2));return t;
    }
    private Button action(String value,boolean primary,Runnable click){
        Button b=new Button(this);b.setText(value);b.setTextSize(14);b.setAllCaps(false);b.setTypeface(null,Typeface.BOLD);
        b.setTextColor(primary?ONACCENT:INK);b.setMinHeight(dp(48));b.setMinimumHeight(dp(48));b.setPadding(dp(12),dp(8),dp(12),dp(8));
        b.setBackground(new RippleDrawable(ColorStateList.valueOf(0x227b947f),surface(primary?ACCENT:PANEL,8,primary?0:LINE),null));b.setOnClickListener(v->click.run());return b;
    }
    private void pair(LinearLayout parent,String first,Runnable a,String second,Runnable b){
        LinearLayout r=row(parent);
        LinearLayout.LayoutParams left=new LinearLayout.LayoutParams(0,-2,1);left.setMargins(0,dp(4),dp(5),dp(4));
        LinearLayout.LayoutParams right=new LinearLayout.LayoutParams(0,-2,1);right.setMargins(dp(5),dp(4),0,dp(4));
        r.addView(action(first,true,a),left);r.addView(action(second,false,b),right);
    }
    private void screen(){
        frame=new LinearLayout(this);frame.setSaveFromParentEnabled(false);frame.setOrientation(LinearLayout.VERTICAL);frame.setBackgroundColor(BG);
        root=column();root.setPadding(dp(20),dp(16),dp(20),dp(24));
        ScrollView scroll=new ScrollView(this);scroll.setFillViewport(true);scroll.setClipToPadding(false);
        if(Build.VERSION.SDK_INT>=35){
            frame.setOnApplyWindowInsetsListener((view,insets)->{
                android.graphics.Insets bars=insets.getInsets(WindowInsets.Type.systemBars()|WindowInsets.Type.displayCutout());
                view.setPadding(bars.left,bars.top,bars.right,bars.bottom);return insets;
            });
        }else{frame.setFitsSystemWindows(true);}
        scroll.addView(root);frame.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));setContentView(frame);frame.requestApplyInsets();
    }
    private void text(LinearLayout box,String value,int size){
        TextView t=new TextView(this);t.setText(value);t.setTextSize(size);t.setTextColor(size>=24?Color.rgb(121,223,190):Color.rgb(233,240,247));if(size>=24)t.setTypeface(null,Typeface.BOLD);t.setPadding(0,pad/2,0,pad/2);box.addView(t);
    }
    private void button(LinearLayout box,String label,Runnable click){
        Button b=action(label,false,click);LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,-2);
        lp.setMargins(0,dp(5),0,dp(5));box.addView(b,lp);
    }
    private EditText field(LinearLayout box,String hint,String value,int max){
        EditText e=new EditText(this);e.setSaveEnabled(false);e.setSaveFromParentEnabled(false);e.setHint(hint);e.setHintTextColor(MUTED);e.setTextColor(INK);e.setTextSize(16);e.setText(value);e.setFilters(new InputFilter[]{new InputFilter.LengthFilter(max)});e.setPadding(dp(14),dp(12),dp(14),dp(12));e.setBackground(surface(PANEL,8,LINE));LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,-2);lp.setMargins(0,dp(6),0,dp(8));box.addView(e,lp);return e;
    }
    private void backupPicker(){
        new PrivateDialogBuilder(this).setTitle(tr("Export library backup","Exporter la bibliothèque"))
            .setMessage(tr("This file contains your private drafts in readable, unencrypted JSON. Choose a trusted destination.","Ce fichier contient vos brouillons privés en JSON non chiffré. Choisissez un emplacement de confiance."))
            .setNegativeButton(tr("Cancel","Annuler"),null)
            .setPositiveButton(tr("Continue","Continuer"),(d,w)->{
                Intent i=new Intent(Intent.ACTION_CREATE_DOCUMENT).setType("application/json").addCategory(Intent.CATEGORY_OPENABLE);
                i.putExtra(Intent.EXTRA_TITLE,"nexus-drafts.json");startActivityForResult(i,BACKUP);
            }).show();
    }
    private String securityFileLabel(String state){
        switch(state){
            case "present_unverified":return tr("Present · not verified","Présent · non vérifié");
            case "missing":return tr("Missing","Absent");
            case "empty":return tr("Empty file","Fichier vide");
            case "not_regular":return tr("Unexpected file type","Type de fichier inattendu");
            default:return tr("Metadata unavailable","Métadonnées indisponibles");
        }
    }
    private void securityCenter(){
        if(locallyLocked())return;
        android.app.KeyguardManager manager=(android.app.KeyguardManager)getSystemService(KEYGUARD_SERVICE);
        java.util.Map<String,String> status=MobileSecurityStatus.report(store.isEncrypted(),localAuthEnabled(),
            manager!=null&&manager.isDeviceSecure(),
            new java.io.File(getNoBackupFilesDir(),"drafts-active.nxd"),
            getDatabasePath("drafts.db"),
            new java.io.File(getNoBackupFilesDir(),"draft-recovery.nxd"));
        LinearLayout panel=column();
        label(panel,tr("Privacy and control","Confidentialité et contrôle"),22,INK,true);
        label(panel,tr("Local configuration and file metadata only. Not an audit or certification.","Configuration et métadonnées locales uniquement. Ni audit ni certification."),14,MUTED,false);
        label(panel,tr("Active drafts","Brouillons actifs"),18,INK,true);
        label(panel,store.isEncrypted()?tr("Encrypted mode selected","Mode chiffré sélectionné"):tr("Standard storage","Stockage standard"),15,INK,false);
        label(panel,tr("Encrypted file: ","Fichier chiffré : ")+securityFileLabel(status.get("active_file")),14,MUTED,false);
        label(panel,tr("Legacy SQLite: ","SQLite d’origine : ")+securityFileLabel(status.get("legacy_file")),14,MUTED,false);
        label(panel,tr("An original SQLite file may retain readable private drafts.","Une base SQLite d’origine peut encore contenir des brouillons lisibles."),14,MUTED,false);
        label(panel,tr("Local interface lock","Verrouillage local"),18,INK,true);
        label(panel,localAuthEnabled()?tr("Enabled","Activé"):tr("Disabled","Désactivé"),15,INK,false);
        label(panel,manager!=null&&manager.isDeviceSecure()?tr("System credential configured","Code système configuré"):tr("System credential unavailable or not configured","Code système absent ou indisponible"),14,MUTED,false);
        label(panel,tr("Keys and recovery","Clés et récupération"),18,INK,true);
        label(panel,tr("Key validity and hardware protection not tested.","Validité des clés et protection matérielle non vérifiées."),14,MUTED,false);
        label(panel,tr("Device recovery file: ","Copie locale : ")+securityFileLabel(status.get("recovery_file")),14,MUTED,false);
        label(panel,tr("Keep an independent backup. Presence does not prove recoverability.","Gardez une sauvegarde indépendante. La présence ne prouve pas la récupération."),14,MUTED,false);
        label(panel,tr("Signed knowledge and updates","Connaissances signées et mises à jour"),18,INK,true);
        label(panel,tr("Active signed library is not encrypted by NEXUS. Signature and update verification are separate operations.","La bibliothèque signée active n’est pas chiffrée par NEXUS. Les signatures et mises à jour sont vérifiées séparément."),14,MUTED,false);
        ScrollView scroll=new ScrollView(this);scroll.addView(panel);
        PrivateDialogBuilder builder=new PrivateDialogBuilder(this);
        builder.setTitle(tr("Security center","Centre de sécurité")).setView(scroll).setPositiveButton(tr("Close","Fermer"),null);
        if(localAuthEnabled())builder.setNeutralButton(tr("Lock now","Verrouiller"),(dialog,which)->lockLocalNow());
        builder.show();
    }
    private void migrateActiveDrafts(){
        new PrivateDialogBuilder(this).setTitle(tr("Encrypt active drafts?","Chiffrer les brouillons actifs ?"))
            .setMessage(tr("Saved drafts will move to encrypted storage (4 MiB limit). The original SQLite copy remains unencrypted. Keep an independent portable backup. Losing the device key may prevent access.","Les brouillons enregistrés seront migrés vers un stockage chiffré (4 Mio maximum). La copie SQLite originale reste non chiffrée. Gardez une sauvegarde portable indépendante. La perte de la clé peut empêcher l’accès."))
            .setNegativeButton(tr("Cancel","Annuler"),null)
            .setPositiveButton(tr("Migrate","Migrer"),(dialog,which)->{
                if(deviceRecoveryBusy)return;
                deviceRecoveryBusy=true;
                new Thread(()->{
                    boolean success=false;
                    try(DraftStore local=new DraftStore(getApplicationContext())){local.migrateActive();success=true;}
                    catch(RuntimeException e){diagnostic("Active draft migration",e);}
                    final boolean done=success;
                    runOnUiThread(()->{
                        deviceRecoveryBusy=false;
                        if(isDestroyed()||isFinishing())return;
                        if(!editing)home();
                        Toast.makeText(this,done?tr("Encrypted storage activated","Stockage chiffré activé"):
                            tr("Migration not confirmed; check storage status","Migration non confirmée ; vérifiez le stockage"),Toast.LENGTH_LONG).show();
                    });
                },"nexus-active-draft-migration").start();
            }).show();
    }
    private void deviceDraftRecovery(boolean restore){
        new PrivateDialogBuilder(this)
            .setTitle(restore?tr("Restore device recovery copy","Restaurer la copie locale"):tr("Create device recovery copy","Créer une copie locale"))
            .setMessage(restore?tr("Restore missing drafts from the encrypted device copy. Existing drafts are not overwritten.","Restaure les brouillons manquants depuis la copie chiffrée de cet appareil. Aucun brouillon existant ne sera écrasé."):
                tr("Replace the previous device recovery copy with all saved drafts (4 MiB limit). The key stays in Android Keystore. This copy cannot survive app removal or key loss; keep a separate portable backup. This is separate from active draft storage.","Remplace la copie locale précédente par les brouillons enregistrés (4 Mio maximum). La clé reste dans Android Keystore. La désinstallation ou la perte de la clé rend cette copie inutilisable ; gardez une sauvegarde portable séparée. Cette copie est distincte du stockage actif."))
            .setNegativeButton(tr("Cancel","Annuler"),null)
            .setPositiveButton(tr("Continue","Continuer"),(dialog,which)->{
                if(deviceRecoveryBusy)return;
                deviceRecoveryBusy=true;
                new Thread(()->{
                    try(DraftStore local=new DraftStore(getApplicationContext())){
                        DeviceDraftVault vault=new DeviceDraftVault(getApplicationContext());
                        int count=restore?local.restore(vault.restore()):vault.save(local.backup());
                        runOnUiThread(()->{
                            deviceRecoveryBusy=false;
                            if(isDestroyed()||isFinishing())return;
                            if(restore&&!editing)home();
                            Toast.makeText(this,count+(restore?tr(" drafts restored"," brouillons restaurés"):tr(" drafts protected in device copy"," brouillons protégés dans la copie locale")),Toast.LENGTH_LONG).show();
                        });
                    }catch(Exception e){runOnUiThread(()->{
                        deviceRecoveryBusy=false;
                        if(!isDestroyed()&&!isFinishing())Toast.makeText(this,tr("Device recovery failed: key unavailable, damaged copy or size limit","Récupération locale échouée : clé indisponible, copie endommagée ou limite dépassée"),Toast.LENGTH_LONG).show();
                    });}
                },"nexus-device-recovery").start();
            }).show();
    }
    private void backupResult(Intent data){
        if(data==null||data.getData()==null)return;
        try{
            byte[] bytes=DraftBackup.encode(store.backup());
            try(OutputStream out=getContentResolver().openOutputStream(data.getData(),"wt")){
                if(out==null)throw new java.io.IOException("No output");out.write(bytes);
            }
            Toast.makeText(this,tr("Library exported","Bibliothèque sauvegardée"),Toast.LENGTH_SHORT).show();
        }catch(Exception e){Toast.makeText(this,tr("Backup failed (4 MiB limit)","Échec de sauvegarde (limite de 4 Mio)"),Toast.LENGTH_LONG).show();}
    }
    private void restoreResult(Intent data){
        if(data==null||data.getData()==null)return;
        try(java.io.InputStream in=getContentResolver().openInputStream(data.getData())){
            java.util.List<DraftBackup.Entry> entries=DraftBackup.decode(in);
            new PrivateDialogBuilder(this).setTitle(tr("Restore documents?","Restaurer les documents ?"))
                .setMessage(entries.size()+tr(" entries. Existing drafts will not be overwritten; identical drafts are skipped."," entrées. Aucun brouillon existant ne sera écrasé ; les doublons seront ignorés."))
                .setNegativeButton(tr("Cancel","Annuler"),null)
                .setPositiveButton(tr("Restore","Restaurer"),(d,w)->{
                    try{int added=store.restore(entries);home();Toast.makeText(this,added+tr(" drafts restored"," brouillons restaurés"),Toast.LENGTH_LONG).show();}
                    catch(RuntimeException e){diagnostic("Restore backup",e);Toast.makeText(this,tr("Restore failed; no changes committed","Restauration échouée ; aucune modification enregistrée"),Toast.LENGTH_LONG).show();}
                }).show();
        }catch(Exception e){Toast.makeText(this,tr("Invalid or oversized backup","Sauvegarde invalide ou trop volumineuse"),Toast.LENGTH_LONG).show();}
    }
    private static byte[] boundedCapsule(java.io.InputStream in) throws java.io.IOException {return boundedBytes(in,524288);}
    private static byte[] boundedBytes(java.io.InputStream in,int max) throws java.io.IOException {
        if(in==null)throw new java.io.IOException("No input");
        java.io.ByteArrayOutputStream out=new java.io.ByteArrayOutputStream();
        byte[] buffer=new byte[8192];int n;
        while((n=in.read(buffer))!=-1){if(out.size()+n>max)throw new java.io.IOException("Capsule too large");out.write(buffer,0,n);}
        return out.toByteArray();
    }
    private void offerSignedDocument(String id,byte[] profileBytes,boolean branch) throws Exception {
        if(id==null||!id.matches("[0-9a-f]{64}"))throw new IllegalArgumentException("Invalid selection");
        String profile=StandardCharsets.UTF_8.newDecoder().decode(java.nio.ByteBuffer.wrap(profileBytes)).toString();
        org.json.JSONObject info=new org.json.JSONObject(profile);
        LinearLayout panel=column();
        label(panel,branch?tr("Share complete signed branch","Partager la branche signée complète"):tr("Share one signed document","Partager un document signé"),16,INK,true);
        if(branch)label(panel,tr("Includes this revision and all its verified ancestors. Review their content before approving. Missing ancestors or a batch over 1 MiB will be rejected.","Inclut cette révision et tous ses ancêtres vérifiés. Examinez leur contenu avant autorisation. Ancêtres absents ou lot supérieur à 1 Mio : refus."),14,MUTED,false);
        label(panel,info.getString("bind")+"\n"+id,14,INK,false);
        label(panel,tr("Private server profile. Independently compare the receiver certificate fingerprint. Keep this screen open; one connection only, waiting up to 120 seconds.","Profil serveur privé. Comparez indépendamment l’empreinte du certificat destinataire. Gardez cet écran ouvert ; une seule connexion, attente de 120 secondes maximum."),14,MUTED,false);
        EditText pin=field(panel,tr("Receiver certificate fingerprint","Empreinte du certificat destinataire"),"",64);pin.setSingleLine(true);
        TextView status=label(panel,"",14,INK,false);
        ScrollView scroll=new ScrollView(this);scroll.addView(panel);
        AlertDialog dialog=new PrivateDialogBuilder(this).setTitle(tr("Direct share","Partage direct")).setView(scroll).setPositiveButton(tr("Share","Partager"),null).setNegativeButton(tr("Close","Fermer"),null).create();
        dialog.show();
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{
            String approved=pin.getText().toString().trim();
            if(!approved.matches("[0-9a-f]{64}")){status.setText(tr("Invalid fingerprint","Empreinte invalide"));return;}
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(false);dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setEnabled(false);dialog.setCancelable(false);
            status.setText(tr("Preparing share; connect from receiver…","Préparation du partage ; connectez le destinataire…"));
            new Thread(()->{
                String result;
                try{
                    org.json.JSONObject receipt=new org.json.JSONObject(NativeCompute.library(getFilesDir(),branch?"serve-branch":"serve-bundle",id,profile,approved));
                    result=receipt.getBoolean("receiver_save_reported")?tr("Receiver reports verified save.","Le destinataire confirme une sauvegarde vérifiée."):tr("Document transmitted; save not confirmed.","Document transmis ; sauvegarde non confirmée.");
                }catch(Exception e){result=tr("Share ended: timeout, rejected connection or unavailable profile","Partage terminé : délai dépassé, connexion refusée ou profil indisponible");}
                final String display=result;
                runOnUiThread(()->{if(!isDestroyed()&&dialog.isShowing()){status.setText(display);dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setEnabled(true);dialog.setCancelable(true);}});
            },"nexus-direct-send").start();
        });
    }
    private void receiveSignedBatch(byte[] profileBytes) throws Exception {
        String profile=StandardCharsets.UTF_8.newDecoder().decode(java.nio.ByteBuffer.wrap(profileBytes)).toString();
        org.json.JSONObject info=new org.json.JSONObject(profile);
        LinearLayout panel=column();
        label(panel,tr("Receive one signed batch from an approved local peer.","Recevoir un lot signé d’un appareil local approuvé."),16,INK,true);
        label(panel,info.getString("endpoint")+" · "+info.getString("hostname"),14,INK,false);
        label(panel,tr("The profile contains a private client key. Keep it private. Compare the server certificate fingerprint independently before connecting.","Le profil contient une clé privée client. Protégez-le. Comparez l’empreinte du certificat serveur par un canal indépendant avant la connexion."),14,MUTED,false);
        EditText pin=field(panel,tr("Server certificate fingerprint","Empreinte du certificat serveur"),"",64);pin.setSingleLine(true);
        TextView status=label(panel,"",14,INK,false);
        ScrollView scroll=new ScrollView(this);scroll.addView(panel);
        AlertDialog dialog=new PrivateDialogBuilder(this).setTitle(tr("Direct signed transfer","Transfert signé direct")).setView(scroll).setPositiveButton(tr("Receive","Recevoir"),null).setNegativeButton(tr("Close","Fermer"),null).create();
        dialog.show();
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{
            String expected=pin.getText().toString().trim();
            if(!expected.matches("[0-9a-f]{64}")){status.setText(tr("Invalid fingerprint","Empreinte invalide"));return;}
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(false);
            dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setEnabled(false);
            dialog.setCancelable(false);
            status.setText(tr("Connecting and verifying…","Connexion et vérification…"));
            new Thread(()->{
                String result;
                try{
                    org.json.JSONObject report=new org.json.JSONObject(NativeCompute.library(getFilesDir(),"receive-bundle",expected,profile));
                    result=report.getInt("documents")+tr(" verified documents received. Missing parents in batch: "," documents vérifiés reçus. Parents absents du lot : ")+report.getJSONArray("missing_parents").length();
                }catch(Exception e){result=tr("Transfer rejected or storage unavailable","Transfert refusé ou stockage indisponible");}
                final String display=result;
                runOnUiThread(()->{if(!isDestroyed()&&dialog.isShowing()){status.setText(display);dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setEnabled(true);dialog.setCancelable(true);}});
            },"nexus-direct-receive").start();
        });
    }
    private void encryptedBackupDialog(String encrypted){
        boolean restore=encrypted!=null;
        LinearLayout panel=column();
        label(panel,tr("Use a strong passphrase of at least 12 UTF-8 bytes. Lost passphrases cannot be recovered. The active library is not encrypted.","Utilisez une phrase secrète forte d’au moins 12 octets UTF-8. Une phrase perdue ne peut être récupérée. La bibliothèque active n’est pas chiffrée."),14,MUTED,false);
        EditText pass=field(panel,tr("Passphrase","Phrase secrète"),"",256);
        pass.setInputType(android.text.InputType.TYPE_CLASS_TEXT|android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD);
        EditText confirm=restore?null:field(panel,tr("Repeat passphrase","Confirmer la phrase secrète"),"",256);
        if(confirm!=null)confirm.setInputType(android.text.InputType.TYPE_CLASS_TEXT|android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD);
        TextView status=label(panel,"",14,INK,false);
        AlertDialog dialog=new PrivateDialogBuilder(this).setTitle(restore?tr("Restore encrypted backup","Restaurer la sauvegarde chiffrée"):tr("Encrypt signed backup","Chiffrer la sauvegarde signée")).setView(panel).setPositiveButton(restore?tr("Restore","Restaurer"):tr("Encrypt","Chiffrer"),null).setNegativeButton(tr("Cancel","Annuler"),null).create();
        dialog.show();
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{
            String secret=pass.getText().toString();
            if(secret.getBytes(StandardCharsets.UTF_8).length<12||(!restore&&!secret.equals(confirm.getText().toString()))){status.setText(tr("Passphrase too short or confirmation differs","Phrase trop courte ou confirmation différente"));return;}
            pass.setText("");if(confirm!=null)confirm.setText("");
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(false);dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setEnabled(false);dialog.setCancelable(false);
            status.setText(tr("Working…","Traitement…"));
            new Thread(()->{
                try{
                    String result=NativeCompute.library(getFilesDir(),restore?"restore-encrypted":"encrypt-bundle","",restore?encrypted:"",secret);
                    runOnUiThread(()->{
                        if(isDestroyed()||!dialog.isShowing())return;
                        dialog.dismiss();
                        if(restore){Toast.makeText(this,tr("Verified backup restored without replacing existing documents","Sauvegarde vérifiée restaurée sans écraser les documents existants"),Toast.LENGTH_LONG).show();}
                        else{
                            pendingSignedBundle=result.getBytes(StandardCharsets.UTF_8);
                            startActivityForResult(new Intent(Intent.ACTION_CREATE_DOCUMENT).setType("application/json").addCategory(Intent.CATEGORY_OPENABLE).putExtra(Intent.EXTRA_TITLE,"nexus-encrypted-backup.json"),BUNDLE_EXPORT);
                        }
                    });
                }catch(Exception e){runOnUiThread(()->{if(!isDestroyed()&&dialog.isShowing()){status.setText(tr("Backup rejected: wrong passphrase, damaged file, busy or over limit","Sauvegarde refusée : phrase incorrecte, fichier altéré, bibliothèque occupée ou limite dépassée"));dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(true);dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setEnabled(true);dialog.setCancelable(true);}});}
            },"nexus-encrypted-backup").start();
        });
    }
    private void exportSignedBundle(String id){exportSignedBundle(id,false);}
    private void exportSignedBundle(String id,boolean branch){
        try{
            pendingSignedBundle=NativeCompute.library(getFilesDir(),branch?"export-branch":"export-bundle",id,"").getBytes(StandardCharsets.UTF_8);
            startActivityForResult(new Intent(Intent.ACTION_CREATE_DOCUMENT).setType("application/json").addCategory(Intent.CATEGORY_OPENABLE).putExtra(Intent.EXTRA_TITLE,"nexus-signed-bundle.json"),BUNDLE_EXPORT);
        }catch(Exception e){pendingSignedBundle=null;Toast.makeText(this,tr("Export rejected: empty, damaged or over 1 MiB. Export individual documents instead.","Export refusé : vide, altéré ou supérieur à 1 Mio. Exportez les documents individuellement."),Toast.LENGTH_LONG).show();}
    }
    private void showCapsule(org.json.JSONObject doc) throws org.json.JSONException {
        LinearLayout panel=column();
        label(panel,doc.getString("title"),20,INK,true);
        label(panel,tr("Signature and content verified. Author identity and ancestors not independently verified.","Signature et contenu vérifiés. Identité de l’auteur et ancêtres non vérifiés indépendamment."),14,MUTED,false);
        TextView details=label(panel,tr("Author: ","Auteur : ")+doc.getString("author")+"\n"+doc.getString("id")+"\n\n"+doc.getString("text"),15,INK,false);
        details.setTextIsSelectable(true);
        String revisionId=doc.getString("id");
        button(panel,tr("Create child revision","Créer une révision enfant"),()->authorDialog(revisionId));
        button(panel,tr("Verify local ancestry","Vérifier l’historique local"),()->{
            try{org.json.JSONObject r=new org.json.JSONObject(NativeCompute.library(getFilesDir(),"ancestry",revisionId,""));new PrivateDialogBuilder(this).setMessage(r.getInt("verified_revisions")+tr(" verified revisions; missing ancestors: "," révisions vérifiées ; ancêtres absents : ")+r.getJSONArray("missing_parents").length()).setPositiveButton("OK",null).show();}catch(Exception e){Toast.makeText(this,tr("Ancestry verification failed","Vérification de l’historique échouée"),Toast.LENGTH_LONG).show();}
        });
        button(panel,tr("Export this signed document","Exporter ce document signé"),()->exportSignedBundle(revisionId));
        button(panel,tr("Export complete branch","Exporter la branche complète"),()->new PrivateDialogBuilder(this).setMessage(tr("Exports this document and all its verified ancestors, unencrypted. Review their content before sharing. Missing ancestors or a batch over 1 MiB will be rejected.","Exporte ce document et tous ses ancêtres vérifiés, sans chiffrement. Vérifiez leur contenu avant partage. Ancêtres absents ou lot supérieur à 1 Mio : refus.")).setNegativeButton(tr("Cancel","Annuler"),null).setPositiveButton(tr("Export","Exporter"),(d,w)->exportSignedBundle(revisionId,true)).show());
        button(panel,tr("Share this document directly","Partager ce document directement"),()->{
            selectedForSend=revisionId;selectedBranchForSend=false;
            startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("application/json").addCategory(Intent.CATEGORY_OPENABLE),SENDER_PROFILE);
        });
        button(panel,tr("Share complete branch directly","Partager directement la branche complète"),()->{
            selectedForSend=revisionId;selectedBranchForSend=true;
            startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("application/json").addCategory(Intent.CATEGORY_OPENABLE),SENDER_PROFILE);
        });
        ScrollView scroll=new ScrollView(this);scroll.addView(panel);
        new PrivateDialogBuilder(this).setTitle(tr("Signed knowledge","Connaissance signée")).setView(scroll).setPositiveButton(tr("Close","Fermer"),null).show();
    }
    private void authorRecovery(String recovery){
        boolean restore=recovery!=null;
        LinearLayout panel=column();
        label(panel,tr("Encrypted identity backup. Keep the file private and record your fingerprint separately. Restoration never replaces an existing author key. A lost passphrase cannot be recovered.","Sauvegarde chiffrée d’identité. Gardez le fichier privé et notez séparément votre empreinte. La restauration ne remplace jamais une clé existante. Une phrase secrète perdue ne peut être récupérée."),14,MUTED,false);
        EditText pass=field(panel,tr("Original passphrase","Phrase secrète originale"),"",256);pass.setInputType(android.text.InputType.TYPE_CLASS_TEXT|android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD);
        EditText pin=restore?field(panel,tr("Original trusted fingerprint","Empreinte originale de confiance"),"",64):null;
        TextView status=label(panel,"",14,INK,false);status.setTextIsSelectable(true);
        AlertDialog dialog=new PrivateDialogBuilder(this).setTitle(tr("Author identity recovery","Récupération d’identité")).setView(panel).setPositiveButton(restore?tr("Restore","Restaurer"):tr("Export","Exporter"),null).setNegativeButton(tr("Close","Fermer"),null).create();
        dialog.show();
        dialog.getButton(-1).setOnClickListener(v->{
            String secret=pass.getText().toString(),expected=restore?pin.getText().toString().trim():"";
            if(secret.getBytes(StandardCharsets.UTF_8).length<12||(restore&&!expected.matches("[0-9a-f]{64}"))){status.setText(tr("Invalid passphrase or fingerprint","Phrase ou empreinte invalide"));return;}
            pass.setText("");dialog.getButton(-1).setEnabled(false);dialog.getButton(-2).setEnabled(false);dialog.setCancelable(false);
            new Thread(()->{
                try{
                    String json=NativeCompute.library(getFilesDir(),restore?"author-restore":"author-export",expected,restore?recovery:"",secret);
                    String fingerprint=new org.json.JSONObject(json).getString("fingerprint");
                    runOnUiThread(()->{
                        if(isDestroyed()||!dialog.isShowing())return;
                        status.setText(tr("Author fingerprint: ","Empreinte d’auteur : ")+fingerprint);
                        dialog.getButton(-2).setEnabled(true);dialog.setCancelable(true);
                        if(!restore){
                            pendingSignedBundle=json.getBytes(StandardCharsets.UTF_8);
                            startActivityForResult(new Intent(Intent.ACTION_CREATE_DOCUMENT).setType("application/json").addCategory(Intent.CATEGORY_OPENABLE).putExtra(Intent.EXTRA_TITLE,"nexus-author-recovery.json"),BUNDLE_EXPORT);
                        }
                    });
                }catch(Exception e){runOnUiThread(()->{if(!isDestroyed()&&dialog.isShowing()){status.setText(tr("Recovery operation rejected","Opération de récupération refusée"));dialog.getButton(-1).setEnabled(true);dialog.getButton(-2).setEnabled(true);dialog.setCancelable(true);}});}
            },"nexus-author-recovery").start();
        });
    }
    private void authorDialog(String parent){
        LinearLayout panel=column();
        label(panel,tr("Local author identity. Protect the passphrase: no password recovery. Signing is not proof of factual truth.","Identité locale d’auteur. Conservez la phrase secrète : aucune récupération du mot de passe. Une signature ne prouve pas la vérité."),14,MUTED,false);
        EditText pass=field(panel,tr("Passphrase","Phrase secrète"),"",256);pass.setInputType(android.text.InputType.TYPE_CLASS_TEXT|android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD);
        EditText confirm=field(panel,tr("Repeat for new identity","Confirmer pour créer une identité"),"",256);confirm.setInputType(android.text.InputType.TYPE_CLASS_TEXT|android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD);
        EditText title=field(panel,tr("Title","Titre"),"",200);
        EditText content=field(panel,tr("Knowledge text","Texte de connaissance"),"",32768);content.setMinLines(5);
        if(!parent.isEmpty())label(panel,tr("Parent revision: ","Révision parente : ")+parent,12,MUTED,false);
        TextView status=label(panel,"",14,INK,false);status.setTextIsSelectable(true);
        ScrollView scroll=new ScrollView(this);scroll.addView(panel);
        AlertDialog dialog=new PrivateDialogBuilder(this).setTitle(tr("Sign knowledge","Signer une connaissance")).setView(scroll).setPositiveButton(tr("Sign and save","Signer et enregistrer"),null).setNeutralButton(tr("Create identity","Créer identité"),null).setNegativeButton(tr("Close","Fermer"),null).create();
        dialog.show();
        java.util.function.Consumer<Boolean> run=creating->{
            String secret=pass.getText().toString();
            if(secret.getBytes(StandardCharsets.UTF_8).length<12||(creating&&!secret.equals(confirm.getText().toString()))){status.setText(tr("Passphrase too short or confirmation differs","Phrase trop courte ou confirmation différente"));return;}
            String t=title.getText().toString(),body=content.getText().toString();
            pass.setText("");confirm.setText("");
            dialog.setCancelable(false);dialog.getButton(-1).setEnabled(false);dialog.getButton(-2).setEnabled(false);dialog.getButton(-3).setEnabled(false);
            status.setText(tr("Working…","Traitement…"));
            new Thread(()->{
                String result;
                try{
                    org.json.JSONObject payload=new org.json.JSONObject().put("title",t).put("text",body).put("parent",parent);
                    org.json.JSONObject r=new org.json.JSONObject(NativeCompute.library(getFilesDir(),creating?"author-create":"author-publish","",creating?"":payload.toString(),secret));
                    result=(creating?tr("Author fingerprint: ","Empreinte d’auteur : "):tr("Signed revision saved: ","Révision signée enregistrée : "))+r.getString(creating?"fingerprint":"id");
                }catch(Exception e){result=tr("Operation rejected: invalid data, passphrase, existing identity or missing ancestry","Opération refusée : données, phrase secrète, identité existante ou ancêtres absents");}
                final String display=result;runOnUiThread(()->{if(!isDestroyed()&&dialog.isShowing()){status.setText(display);dialog.setCancelable(true);dialog.getButton(-1).setEnabled(true);dialog.getButton(-2).setEnabled(true);dialog.getButton(-3).setEnabled(true);}});
            },"nexus-author").start();
        };
        dialog.getButton(-1).setOnClickListener(v->run.accept(false));dialog.getButton(-3).setOnClickListener(v->run.accept(true));
    }
    private void evaluateLearningPlan(byte[] bytes) throws Exception {
        String plan=StandardCharsets.UTF_8.newDecoder().decode(java.nio.ByteBuffer.wrap(bytes)).toString();
        new org.json.JSONObject(plan);
        new PrivateDialogBuilder(this).setTitle(tr("Evaluate local learning","Évaluer l’apprentissage local")).setMessage(tr("Train a small candidate on explicitly labeled signed documents. Nothing is published or activated. Labels are supplied by the curator.","Entraîner un petit modèle candidat sur des documents signés étiquetés explicitement. Rien n’est publié ni activé. Les étiquettes sont fournies par le curateur.")).setNegativeButton(tr("Cancel","Annuler"),null).setPositiveButton(tr("Evaluate","Évaluer"),(d,w)->{
            new Thread(()->{
                String result;
                try{
                    org.json.JSONObject report=new org.json.JSONObject(NativeCompute.library(getFilesDir(),"learn-evaluate","",plan));
                    result=tr("Training rows: ","Documents d’entraînement : ")+report.getInt("train_rows")+"\n"+tr("Test rows: ","Documents de test : ")+report.getInt("test_rows")+"\n"+tr("Accuracy: ","Exactitude : ")+String.format(java.util.Locale.ROOT,"%.1f%%",100*report.getDouble("accuracy"))+"\n"+tr("Balanced accuracy: ","Exactitude équilibrée : ")+String.format(java.util.Locale.ROOT,"%.1f%%",100*report.getDouble("balanced_accuracy"))+"\n"+tr("Majority baseline: ","Référence majoritaire : ")+String.format(java.util.Locale.ROOT,"%.1f%%",100*report.getDouble("majority_baseline"))+"\n"+(report.getBoolean("candidate_meets_minimum")?tr("Minimum experimental gates met","Seuils expérimentaux atteints"):tr("Insufficient evaluation for a suggestion","Évaluation insuffisante pour une suggestion"))+"\n"+tr("No model activated","Aucun modèle activé");
                    if(!report.isNull("suggestion"))result+="\n"+tr("Candidate suggestion: ","Suggestion du candidat : ")+report.getString("suggestion");
                }catch(Exception e){result=tr("Evaluation rejected: invalid plan, missing documents or repeated data","Évaluation refusée : plan invalide, documents manquants ou données répétées");}
                final String display=result;runOnUiThread(()->{if(!isDestroyed())new PrivateDialogBuilder(this).setTitle(tr("Learning report","Rapport d’apprentissage")).setMessage(display).setPositiveButton("OK",null).show();});
            },"nexus-learning").start();
        }).show();
    }
    private void evidenceDialog(){
        LinearLayout panel=column();
        label(panel,tr("Exact excerpts from verified local documents. Not a generative AI or factual verdict.","Extraits exacts de documents locaux vérifiés. Ni IA générative ni verdict factuel."),14,MUTED,false);
        EditText query=field(panel,tr("Search terms","Termes de recherche"),"",200);
        TextView output=label(panel,"",15,INK,false);output.setTextIsSelectable(true);
        ScrollView scroll=new ScrollView(this);scroll.addView(panel);
        AlertDialog dialog=new PrivateDialogBuilder(this).setTitle(tr("Evidence assistant","Assistant de preuves")).setView(scroll).setPositiveButton(tr("Find evidence","Chercher les preuves"),null).setNegativeButton(tr("Close","Fermer"),null).create();
        dialog.show();
        dialog.getButton(-1).setOnClickListener(v->{
            String q=query.getText().toString().trim();dialog.getButton(-1).setEnabled(false);output.setText(tr("Searching…","Recherche…"));
            new Thread(()->{
                String result;
                try{
                    org.json.JSONArray hits=new org.json.JSONArray(NativeCompute.library(getFilesDir(),"evidence","",q));StringBuilder text=new StringBuilder();
                    for(int i=0;i<hits.length();i++){org.json.JSONObject h=hits.getJSONObject(i);text.append(h.getString("title")).append("\n").append(h.getString("excerpt")).append("\n").append(h.getString("id")).append(" · UTF-8 +").append(h.getInt("byte_offset")).append("\n\n");}
                    result=hits.length()==0?tr("No local evidence","Aucune preuve locale correspondante"):text.toString();
                }catch(Exception e){result=tr("Search rejected","Recherche refusée");}
                final String display=result;runOnUiThread(()->{if(!isDestroyed()&&dialog.isShowing()){output.setText(display);dialog.getButton(-1).setEnabled(true);}});
            },"nexus-evidence").start();
        });
    }
    private void openCapsule(){
        LinearLayout panel=column();
        label(panel,tr("Signed local library · up to 128 documents","Bibliothèque signée locale · 128 documents maximum"),16,INK,true);
        EditText search=field(panel,tr("Search text and titles","Rechercher textes et titres"),"",200);
        android.widget.CheckBox vector=new android.widget.CheckBox(this);vector.setText(tr("TF-IDF relevance (partial matches)","Pertinence TF-IDF (correspondances partielles)"));panel.addView(vector);
        LinearLayout rows=column();panel.addView(rows);
        ScrollView scroll=new ScrollView(this);scroll.addView(panel);
        AlertDialog dialog=new PrivateDialogBuilder(this).setTitle(tr("Signed knowledge","Connaissances signées")).setView(scroll).setPositiveButton(tr("Close","Fermer"),null).create();
        TextView status=label(rows,tr("Verifying library…","Vérification de la bibliothèque…"),14,MUTED,false);
        dialog.show();
        Runnable refresh=()->{
            final String q=search.getText().toString().trim();final boolean ranked=vector.isChecked();search.setEnabled(false);vector.setEnabled(false);
            rows.removeAllViews();label(rows,tr("Verifying…","Vérification…"),14,MUTED,false);
            new Thread(()->{
                try{
                    org.json.JSONArray entries=new org.json.JSONArray(NativeCompute.library(getFilesDir(),q.isEmpty()?"list":ranked?"search-vector":"search","",q));
                    runOnUiThread(()->{
                        if(isDestroyed()||!dialog.isShowing())return;
                        rows.removeAllViews();search.setEnabled(true);vector.setEnabled(true);
                        for(int i=0;i<entries.length();i++){
                            org.json.JSONObject entry=entries.optJSONObject(i);if(entry==null)continue;
                            String title=entry.optString("title"),id=entry.optString("id");
                            button(rows,title.isEmpty()?id:title,()->{
                                try{showCapsule(new org.json.JSONObject(NativeCompute.library(getFilesDir(),"read",id,"")));}
                                catch(Exception e){Toast.makeText(this,tr("Verification failed","Vérification échouée"),Toast.LENGTH_LONG).show();}
                            });
                        }
                        if(entries.length()==0)label(rows,tr("No matching documents","Aucun document correspondant"),14,MUTED,false);
                    });
                }catch(Exception e){runOnUiThread(()->{if(!isDestroyed()&&dialog.isShowing()){search.setEnabled(true);vector.setEnabled(true);rows.removeAllViews();label(rows,tr("Library verification or search failed","Vérification ou recherche échouée"),14,MUTED,false);}});}
            },"nexus-signed-search").start();
        };
        button(panel,tr("Search text and titles","Rechercher textes et titres"),()->{if(search.isEnabled())refresh.run();});
        button(panel,tr("Create signed knowledge","Créer une connaissance signée"),()->authorDialog(""));
        button(panel,tr("Back up author identity","Sauvegarder l’identité d’auteur"),()->authorRecovery(null));
        button(panel,tr("Restore author identity","Restaurer l’identité d’auteur"),()->startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("application/json").addCategory(Intent.CATEGORY_OPENABLE),AUTHOR_RESTORE));
        button(panel,tr("Evidence assistant","Assistant de preuves"),this::evidenceDialog);
        button(panel,tr("Evaluate learning plan (JSON)","Évaluer un plan d’apprentissage (JSON)"),()->startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("application/json").addCategory(Intent.CATEGORY_OPENABLE),LEARNING_PLAN));
        refresh.run();
    }
    private void updateDialog(){
        LinearLayout panel=column();
        String version;
        try{version=getPackageManager().getPackageInfo(getPackageName(),0).versionName;}catch(Exception e){version="0.99.0";}
        final String current=version;
        label(panel,tr("Installed version: ","Version installée : ")+current,16,INK,true);
        label(panel,tr("Verify a signed release manifest with a fingerprint obtained independently. This does not verify or install the APK.","Vérifiez un manifeste signé avec une empreinte obtenue indépendamment. Cela ne vérifie ni n’installe l’APK."),14,MUTED,false);
        EditText signer=field(panel,tr("Trusted signer fingerprint","Empreinte du signataire de confiance"),"",64);signer.setSingleLine(true);
        EditText manifest=field(panel,tr("Signed release JSON","Manifeste JSON signé"),"",16384);
        TextView result=label(panel,"",14,INK,false);result.setTextIsSelectable(true);
        button(panel,tr("Verify update","Vérifier la mise à jour"),()->{
            try{
                org.json.JSONObject checked=NativeCompute.checkUpdate(manifest.getText().toString(),signer.getText().toString().trim(),current);
                String status=checked.getString("status");
                result.setText((status.equals("update_available")?tr("New signed metadata","Nouvelle version signée"):status.equals("current")?tr("Current version","Version actuelle"):tr("Older version rejected","Ancienne version refusée"))+"\n"+checked.getString("version")+" · "+checked.getString("artifact")+"\nBLAKE3: "+checked.getString("blake3")+"\n"+tr("Package not verified; manual installation only.","Fichier non vérifié ; installation manuelle uniquement."));
            }catch(Exception e){result.setText(tr("Invalid or untrusted manifest","Manifeste invalide ou non approuvé"));}
        });
        button(panel,tr("Verify downloaded APK","Vérifier l’APK téléchargé"),()->{
            try{
                String m=manifest.getText().toString(),p=signer.getText().toString().trim();
                org.json.JSONObject checked=NativeCompute.checkUpdate(m,p,current);
                if(!"update_available".equals(checked.getString("status"))||!checked.getString("artifact").endsWith(".apk"))throw new IllegalArgumentException("Not a newer APK");
                pendingUpdateManifest=m;pendingUpdateSigner=p;pendingUpdateVersion=current;
                startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("application/vnd.android.package-archive").addCategory(Intent.CATEGORY_OPENABLE),UPDATE_PACKAGE);
            }catch(Exception e){result.setText(tr("A valid newer signed APK manifest is required","Un manifeste valide d’un APK plus récent est nécessaire"));}
        });
        button(panel,tr("Official releases (Internet)","Versions officielles (Internet)"),()->{
            try{startActivity(new Intent(Intent.ACTION_VIEW,android.net.Uri.parse("https://github.com/ADRI2LX/NEXUS/releases")));}
            catch(Exception e){Toast.makeText(this,tr("Browser unavailable","Navigateur indisponible"),Toast.LENGTH_SHORT).show();}
        });
        ScrollView scroll=new ScrollView(this);scroll.addView(panel);
        new PrivateDialogBuilder(this).setTitle(tr("Application updates","Mises à jour")).setView(scroll).setPositiveButton(tr("Close","Fermer"),null).show();
    }
    private void peerDialog(){
        LinearLayout panel=column();
        label(panel,tr("Enter a known local IPv4 address and UDP port. Discovery does not approve an unknown device.","Saisissez une adresse IPv4 locale connue et le port UDP. La découverte ne donne aucune autorisation."),14,MUTED,false);
        EditText target=field(panel,tr("IPv4:port","IPv4:port"),"",64);
        target.setSingleLine(true);
        TextView result=label(panel,"",14,INK,false);
        result.setTextIsSelectable(true);
        Button scan=action(tr("Discover peer","Découvrir l’appareil"),true,()->{});
        panel.addView(scan);
        ScrollView scroll=new ScrollView(this);scroll.addView(panel);
        AlertDialog dialog=new PrivateDialogBuilder(this).setTitle(tr("Local network","Réseau local")).setView(scroll).setPositiveButton(tr("Close","Fermer"),null).create();
        scan.setOnClickListener(v->{
            String address=target.getText().toString().trim();
            scan.setEnabled(false);result.setText(tr("Discovering…","Recherche…"));
            new Thread(()->{
                String text;
                try{
                    org.json.JSONArray peers=NativeCompute.discover(address);
                    StringBuilder b=new StringBuilder();
                    for(int i=0;i<peers.length();i++){
                        org.json.JSONObject p=peers.getJSONObject(i);
                        b.append(p.getString("endpoint")).append("\n").append(tr("Identity: ","Identité : ")).append(p.getString("identity_fingerprint")).append("\n").append(tr("Certificate: ","Certificat : ")).append(p.getString("certificate_fingerprint")).append("\n").append(tr("Signed response; not approved","Réponse signée ; non approuvé")).append("\n\n");
                    }
                    text=peers.length()==0?tr("No response","Aucune réponse"):b.toString();
                }catch(Exception e){text=tr("Invalid local address, permission or network unavailable","Adresse locale invalide, autorisation ou réseau indisponible");}
                final String display=text;
                runOnUiThread(()->{if(!isDestroyed()&&dialog.isShowing()){result.setText(display);scan.setEnabled(true);}});
            },"nexus-peer-scan").start();
        });
        dialog.show();
    }
    private void scientificDialog(){
        LinearLayout panel=column();
        label(panel,tr("Exact integer and rational calculations. Examples:","Calculs entiers et rationnels exacts. Exemples :")+"\nfraction 1 3 1 6 +\nlinear 3 2\ngcd 12 18\nlcm 12 18\nmean 1 2 4\nstats 1 4 2 3\npoly 2 3 4 5",14,MUTED,false);
        EditText expression=field(panel,tr("Scientific expression","Expression scientifique"),"fraction 1 3 1 6 +",4096);
        TextView result=label(panel,"",18,INK,true);result.setTextIsSelectable(true);
        button(panel,tr("Calculate offline","Calculer hors ligne"),()->{
            try{result.setText(new org.json.JSONObject(NativeCompute.library(getFilesDir(),"scientific","",expression.getText().toString())).getString("result"));}
            catch(Exception e){result.setText(tr("Invalid expression or overflow","Expression invalide ou dépassement"));}
        });
        new PrivateDialogBuilder(this).setTitle(tr("Exact scientific laboratory","Laboratoire scientifique exact")).setView(panel).setPositiveButton(tr("Close","Fermer"),null).show();
    }
    private void computeDialog(){
        LinearLayout panel=column();
        label(panel,tr("Enter a reverse Polish expression, e.g. 2 3 +","Notation polonaise inversée, ex. 2 3 +"),14,MUTED,false);
        EditText expression=field(panel,tr("Expression","Expression"),"2 3 +",4096);
        EditText expected=field(panel,tr("Expected integer","Entier attendu"),"5",21);
        TextView result=label(panel,"",16,INK,true);
        button(panel,tr("Verify locally","Vérifier hors ligne"),()->{
            try{
                long wanted=Long.parseLong(expected.getText().toString().trim());
                long actual=NativeCompute.evaluate(expression.getText().toString());
                result.setText(actual+ (actual==wanted?tr(" · matches"," · résultat conforme"):tr(" · differs"," · résultat différent")));
            }catch(IllegalArgumentException e){result.setText(tr("Invalid integer expression or expected value","Expression ou résultat attendu invalide"));}
            catch(IllegalStateException e){result.setText(tr("Native engine unavailable","Moteur natif indisponible"));}
        });
        button(panel,tr("Scientific calculations","Calculs scientifiques"),this::scientificDialog);
        new PrivateDialogBuilder(this).setTitle(tr("NEXUS laboratory","Laboratoire NEXUS")).setView(panel).setPositiveButton(tr("Close","Fermer"),null).show();
    }
    private void importText(){
        Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("text/plain").addCategory(Intent.CATEGORY_OPENABLE);
        startActivityForResult(i,IMPORT);
    }
    private void navigation(){
        LinearLayout nav=new LinearLayout(this);nav.setOrientation(LinearLayout.HORIZONTAL);nav.setPadding(dp(12),dp(8),dp(12),dp(8));nav.setBackgroundColor(PANEL);
        String[] names={tr("Library","Bibliothèque"),tr("Write","Écrire"),tr("Tools","Outils")};
        Runnable[] actions={this::home,()->edit(null),()->startActivity(new Intent(this,MainActivity.class))};
        for(int i=0;i<3;i++){Button b=action(names[i],i==0,actions[i]);if(i==2)b.setTextColor(AI);LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(0,-2,1);p.setMargins(dp(3),0,dp(3),0);nav.addView(b,p);}
        frame.addView(nav,new LinearLayout.LayoutParams(-1,-2));
    }
    private void home(){
        editing=false;editorTitle=null;editorBody=null;screen();
        label(root,"Nexus",25,ACCENT,true);
        label(root,tr("Your personal library","Votre bibliothèque personnelle"),13,MUTED,false);
        LinearLayout hero=column();hero.setPadding(0,dp(18),0,dp(16));root.addView(hero,new LinearLayout.LayoutParams(-1,-2));
        TextView headline=label(hero,tr("Keep what matters.","Gardez ce qui compte."),34,INK,false);headline.setTypeface(Typeface.create("serif",Typeface.NORMAL));
        label(hero,tr("A quiet space for your notes and discoveries.","Un espace pour vos notes et vos découvertes."),15,MUTED,false);
        label(hero,tr("Offline · private drafts · unsigned","Hors ligne · brouillons privés · non signés"),12,ACCENT,true);
        pair(hero,tr("+ New draft","+ Nouveau"),()->edit(null),tr("Import text","Importer"),this::importText);
        label(root,tr("Documents","Documents"),21,INK,true);
        query=field(root,tr("Search title or content","Rechercher un titre ou contenu"),lastQuery,200);query.setSingleLine(true);query.setImeOptions(EditorInfo.IME_ACTION_SEARCH);
        query.setOnEditorActionListener((v,id,event)->{if(id==EditorInfo.IME_ACTION_SEARCH){refresh();((InputMethodManager)getSystemService(Context.INPUT_METHOD_SERVICE)).hideSoftInputFromWindow(query.getWindowToken(),0);return true;}return false;});
        button(root,tr("Search","Rechercher"),this::refresh);
        button(root,alphabetical?tr("Sort: title (A–Z)","Tri : titre (A–Z)"):tr("Sort: recently updated","Tri : modification récente"),()->{alphabetical=!alphabetical;pageOffset=0;lastQuery=query.getText().toString();home();});
        results=new LinearLayout(this);results.setOrientation(LinearLayout.VERTICAL);root.addView(results);
        refresh();
        label(root,tr("Offline tools","Outils hors ligne"),18,INK,true);
        button(root,tr("Arithmetic laboratory","Laboratoire arithmétique"),this::computeDialog);
        button(root,tr("Discover local peer","Découvrir un appareil local"),this::peerDialog);
        button(root,tr("Import signed text","Importer un texte signé"),()->startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("application/json").addCategory(Intent.CATEGORY_OPENABLE),CAPSULE));
        button(root,tr("Signed knowledge library","Bibliothèque des connaissances signées"),this::openCapsule);
        button(root,tr("Receive direct signed batch","Recevoir un lot signé directement"),()->startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("application/json").addCategory(Intent.CATEGORY_OPENABLE),TRANSFER_PROFILE));
        button(root,tr("Import signed batch","Importer un lot signé"),()->startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("application/json").addCategory(Intent.CATEGORY_OPENABLE),BUNDLE_IMPORT));
        button(root,tr("Encrypted signed backup","Sauvegarde signée chiffrée"),()->encryptedBackupDialog(null));
        button(root,tr("Restore encrypted backup","Restaurer la sauvegarde chiffrée"),()->startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("application/json").addCategory(Intent.CATEGORY_OPENABLE),ENCRYPTED_RESTORE));
        button(root,tr("Export signed library (up to 1 MiB)","Exporter la bibliothèque signée (1 Mio max.)"),()->new PrivateDialogBuilder(this).setMessage(tr("Unencrypted signed documents. Choose a trusted destination.","Documents signés non chiffrés. Choisissez un emplacement de confiance.")).setNegativeButton(tr("Cancel","Annuler"),null).setPositiveButton(tr("Export","Exporter"),(d,w)->exportSignedBundle("")).show());
        button(root,tr("Application updates","Mises à jour"),this::updateDialog);
        label(root,tr("Library care","Gestion de la bibliothèque"),18,INK,true);
        button(root,tr("Security center","Centre de sécurité"),this::securityCenter);
        button(root,localAuthEnabled()?tr("Disable local authentication","Désactiver le verrouillage local"):tr("Enable device authentication","Activer l’authentification système"),()->{
            boolean enable=!localAuthEnabled();
            new PrivateDialogBuilder(this).setTitle(tr("Local interface protection","Protection de l’interface"))
                .setMessage(enable?tr("Use device authentication when opening NEXUS and returning from the background. Android 11+ supports strong biometrics or device credentials; older devices use device credentials. This does not encrypt additional data.","Authentification à l’ouverture et au retour en arrière-plan. Android 11+ : biométrie forte ou code système ; versions antérieures : code système. Cette protection ne chiffre pas de données supplémentaires."):tr("Disable the optional interface lock?","Désactiver le verrouillage optionnel ?"))
                .setNegativeButton(tr("Cancel","Annuler"),null)
                .setPositiveButton(tr("Confirm","Confirmer"),(d,w)->{
                    if(configureLocalAuth(enable))home();
                    else Toast.makeText(this,tr("Configure a secure device credential first","Configurez d’abord un code système sécurisé"),Toast.LENGTH_LONG).show();
                }).show();
        });
        if(localAuthEnabled())button(root,tr("Lock now","Verrouiller maintenant"),this::lockLocalNow);
        label(root,store.isEncrypted()?tr("Encrypted draft storage selected","Stockage chiffré sélectionné"):tr("Standard draft storage","Stockage standard"),14,MUTED,true);
        if(!store.isEncrypted())button(root,tr("Encrypt active drafts","Chiffrer les brouillons actifs"),this::migrateActiveDrafts);
        button(root,tr("Back up documents","Sauvegarder les documents"),this::backupPicker);
        button(root,tr("Encrypted device recovery copy","Copie locale chiffrée"),()->deviceDraftRecovery(false));
        button(root,tr("Restore device recovery copy","Restaurer la copie locale"),()->deviceDraftRecovery(true));
        button(root,tr("Restore a backup","Restaurer une sauvegarde"),()->startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("application/json").addCategory(Intent.CATEGORY_OPENABLE),RESTORE));
        navigation();
    }
    private void refresh(){
        String current=query.getText().toString();if(!current.equals(lastQuery))pageOffset=0;lastQuery=current;
        results.removeAllViews();
        try{
            DraftStore.Page page=store.page(lastQuery,pageOffset,PAGE_SIZE,alphabetical);pageOffset=page.offset;
            java.util.List<DraftStore.Draft> list=page.drafts;
            label(results,page.total+tr(" documents"," documents")+(page.total>0?" · "+(pageOffset+1)+"–"+(pageOffset+list.size()):""),12,MUTED,true);
            if(list.isEmpty()){
                LinearLayout empty=card(results);
                label(empty,lastQuery.isEmpty()?tr("Your first page starts here","Votre première page commence ici"):tr("No matching documents","Aucun résultat"),19,INK,false).setTypeface(Typeface.create("serif",Typeface.NORMAL));
                label(empty,lastQuery.isEmpty()?tr("Create or import a draft to get started.","Créez ou importez un document pour commencer."):tr("Try a different search.","Essayez une autre recherche."),14,MUTED,false);
            }
            for(DraftStore.Draft d:list){
                LinearLayout item=card(results);
                label(item,tr("Draft · stored on this device","Brouillon · sur cet appareil"),12,MUTED,false);
                label(item,d.title,18,INK,true);
                String snippet=d.text.replaceAll("\\s+"," ").trim();if(snippet.length()>140)snippet=snippet.substring(0,140)+"…";
                label(item,snippet,14,MUTED,false);
                item.setContentDescription(d.title);item.setClickable(true);item.setFocusable(true);item.setOnClickListener(v->edit(d));
                label(item,tr("Read or edit →","Lire ou modifier →"),13,ACCENT,true);
            }
            if(pageOffset>0)button(results,tr("Previous page","Page précédente"),()->{pageOffset=Math.max(0,pageOffset-PAGE_SIZE);refresh();});
            if(pageOffset+list.size()<page.total)button(results,tr("Next page","Page suivante"),()->{pageOffset+=PAGE_SIZE;refresh();});
        }catch(RuntimeException e){
            diagnostic("Read drafts",e);LinearLayout error=card(results);
            label(error,tr("Library unavailable","Bibliothèque indisponible"),18,INK,true);
            label(error,e.getClass().getSimpleName(),13,MUTED,false);button(error,tr("Retry","Réessayer"),this::refresh);
        }
    }
    private void edit(DraftStore.Draft draft){edit(draft,"");}
    private void edit(DraftStore.Draft draft,String imported){
        editing=true;screen();label(root,"Nexus / "+tr("Editor","Éditeur"),13,ACCENT,true);label(root,draft==null?tr("New draft","Nouveau document"):tr("Edit draft","Modifier le document"),26,INK,true);label(root,tr("Private local draft · not digitally signed","Brouillon local privé · non signé"),13,MUTED,false);
        editorId=draft==null?0:draft.id;
        initialTitle=draft==null?"":draft.title;initialBody=draft==null?"":draft.text;
        EditText title=field(root,tr("Title","Titre"),initialTitle,DraftRules.MAX_TITLE);title.setSingleLine(true);editorTitle=title;
        EditText body=field(root,tr("Knowledge text","Contenu"),draft==null?imported:draft.text,DraftRules.MAX_TEXT);
        editorBody=body;
        title.setId(0x100001);body.setId(0x100002);
        body.setMinLines(10);body.setGravity(android.view.Gravity.TOP);body.setLineSpacing(dp(4),1.1f);
        root.addView(action(tr("Save draft","Enregistrer"),true,()->{
            try{store.saveChecked(draft==null?0:draft.id,title.getText().toString(),body.getText().toString(),initialTitle,initialBody);home();}
            catch(DraftStore.Conflict e){Toast.makeText(this,tr("Draft changed. Copy your edits before reopening.","Document modifié. Copiez vos modifications avant de le rouvrir."),Toast.LENGTH_LONG).show();}
            catch(RuntimeException e){diagnostic("Save draft",e);Toast.makeText(this,tr("Unable to save","Enregistrement impossible")+" ("+e.getClass().getSimpleName()+")",Toast.LENGTH_LONG).show();}
        }),new LinearLayout.LayoutParams(-1,-2));
        if(draft!=null){
            button(root,tr("Export saved draft as text","Exporter le document enregistré"),()->{
                pendingExport=draft.title+"\n\n"+draft.text;
                Intent i=new Intent(Intent.ACTION_CREATE_DOCUMENT).setType("text/plain").addCategory(Intent.CATEGORY_OPENABLE);
                i.putExtra(Intent.EXTRA_TITLE,"nexus-draft.txt");startActivityForResult(i,EXPORT);
            });
            button(root,tr("Share saved draft","Partager le document enregistré"),()->{
                Intent i=new Intent(Intent.ACTION_SEND).setType("text/plain");
                i.putExtra(Intent.EXTRA_TEXT,draft.title+"\n\n"+draft.text);
                startActivity(Intent.createChooser(i,"Share draft with an app you trust"));
            });
            button(root,tr("Delete saved draft","Supprimer le document enregistré"),()->new PrivateDialogBuilder(this).setTitle("Delete draft?")
                .setMessage("This removes the local database entry, not any exported copies.")
                .setNegativeButton("Cancel",null).setPositiveButton("Delete",(dialog,which)->{try{store.removeChecked(draft.id,initialTitle,initialBody);home();}catch(RuntimeException e){diagnostic("Delete draft",e);Toast.makeText(this,tr("Delete failed","Suppression impossible"),Toast.LENGTH_LONG).show();}}).show());
        }
        button(root,tr("Cancel / library","Retour à la bibliothèque"),this::leaveEditor);
    }
    private boolean dirty(){
        return editing&&editorTitle!=null&&editorBody!=null&&(!initialTitle.equals(editorTitle.getText().toString())||!initialBody.equals(editorBody.getText().toString()));
    }
    private void leaveEditor(){
        if(!dirty()){home();return;}
        new PrivateDialogBuilder(this).setTitle(tr("Unsaved changes","Modifications non enregistrées"))
            .setMessage(tr("Leave without saving this text?","Quitter sans enregistrer ce texte ?"))
            .setNegativeButton(tr("Keep editing","Continuer à écrire"),null)
            .setPositiveButton(tr("Discard","Abandonner"),(d,w)->home()).show();
    }
    @Override protected void onSaveInstanceState(Bundle out){
        super.onSaveInstanceState(out);
        // Do not persist sensitive view hierarchy or editor strings in clear text.
        out.remove("android:viewHierarchyState");
        Bundle state=new Bundle();
        state.putString("export",pendingExport);state.putString("query",lastQuery);state.putInt("pageOffset",pageOffset);state.putBoolean("alphabetical",alphabetical);
        state.putBoolean("editing",editing);
        if(editing&&editorTitle!=null&&editorBody!=null){
            state.putLong("editorId",editorId);state.putString("title",editorTitle.getText().toString());state.putString("body",editorBody.getText().toString());
            state.putString("initialTitle",initialTitle);state.putString("initialBody",initialBody);
        }
        try{out.putByteArray(PrivateUiState.SEALED,uiStateCodec.seal(state));}
        catch(Exception e){out.putBoolean(PrivateUiState.LOST,true);}
        finally{state.clear();}
    }
    @Override protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        if(request==AUTH_REQUEST)return;
        afterLocalAuthentication(()->handleActivityResult(request,result,data));
    }
    private void handleActivityResult(int request,int result,Intent data){
        if(request==AUTHOR_RESTORE){
            if(result==RESULT_OK&&data!=null&&data.getData()!=null){
                try(java.io.InputStream in=getContentResolver().openInputStream(data.getData())){
                    authorRecovery(StandardCharsets.UTF_8.newDecoder().decode(java.nio.ByteBuffer.wrap(boundedBytes(in,4096))).toString());
                }catch(Exception e){Toast.makeText(this,tr("Invalid recovery file","Fichier de récupération invalide"),Toast.LENGTH_LONG).show();}
            }return;
        }
        if(request==LEARNING_PLAN){
            if(result==RESULT_OK&&data!=null&&data.getData()!=null){
                try(java.io.InputStream in=getContentResolver().openInputStream(data.getData())){evaluateLearningPlan(boundedBytes(in,65536));}
                catch(Exception e){Toast.makeText(this,tr("Invalid learning plan","Plan d’apprentissage invalide"),Toast.LENGTH_LONG).show();}
            }return;
        }
        if(request==UPDATE_PACKAGE){
            String m=pendingUpdateManifest,p=pendingUpdateSigner,current=pendingUpdateVersion;
            pendingUpdateManifest=null;pendingUpdateSigner=null;pendingUpdateVersion=null;
            if(result==RESULT_OK&&data!=null&&data.getData()!=null&&m!=null&&p!=null&&current!=null){
                android.net.Uri uri=data.getData();
                new Thread(()->{
                    java.nio.file.Path temp=null;
                    String report;
                    try{
                        org.json.JSONObject checked=NativeCompute.checkUpdate(m,p,current);
                        String name=checked.getString("artifact");long size=checked.getLong("bytes");
                        if(!name.matches("[A-Za-z0-9_.-]{1,120}")||!name.endsWith(".apk")||size<=0||size>2147483648L||!"update_available".equals(checked.getString("status")))throw new java.io.IOException("Invalid package");
                        try(android.database.Cursor c=getContentResolver().query(uri,new String[]{android.provider.OpenableColumns.DISPLAY_NAME},null,null,null)){
                            if(c==null||!c.moveToFirst()||!name.equals(c.getString(0)))throw new java.io.IOException("Filename mismatch");
                        }
                        temp=java.nio.file.Files.createTempDirectory(getCacheDir().toPath(),"nexus-update-");
                        java.io.File f=temp.resolve(name).toFile();
                        try(java.io.InputStream in=getContentResolver().openInputStream(uri);java.io.FileOutputStream out=new java.io.FileOutputStream(f)){
                            if(in==null)throw new java.io.IOException("No input");
                            byte[] buf=new byte[65536];long total=0;int n;
                            while((n=in.read(buf))!=-1){total+=n;if(total>size)throw new java.io.IOException("Oversized");out.write(buf,0,n);}
                            if(total!=size)throw new java.io.IOException("Incomplete");
                        }
                        if(!NativeCompute.checkUpdate(m,p,current,f).getBoolean("package_verified"))throw new java.io.IOException("Mismatch");
                        report=tr("APK bytes match the signed manifest. Android must still verify the app signing certificate during manual installation. No installation performed.","Les octets de l’APK correspondent au manifeste signé. Android doit encore contrôler le certificat de signature de l’application lors de l’installation manuelle. Aucune installation effectuée.");
                    }catch(Exception e){report=tr("APK verification failed","Vérification de l’APK échouée");}
                    finally{if(temp!=null){try(java.nio.file.DirectoryStream<java.nio.file.Path> entries=java.nio.file.Files.newDirectoryStream(temp)){for(java.nio.file.Path f:entries)java.nio.file.Files.deleteIfExists(f);}catch(Exception ignored){}try{java.nio.file.Files.deleteIfExists(temp);}catch(Exception ignored){}}}
                    final String display=report;runOnUiThread(()->{if(!isDestroyed())new PrivateDialogBuilder(this).setMessage(display).setPositiveButton("OK",null).show();});
                },"nexus-update-package").start();
            }return;
        }
        if(request==ENCRYPTED_RESTORE){
            if(result==RESULT_OK&&data!=null&&data.getData()!=null){
                try(java.io.InputStream in=getContentResolver().openInputStream(data.getData())){
                    byte[] bytes=boundedBytes(in,2100000);
                    encryptedBackupDialog(StandardCharsets.UTF_8.newDecoder().decode(java.nio.ByteBuffer.wrap(bytes)).toString());
                }catch(Exception e){Toast.makeText(this,tr("Invalid backup","Sauvegarde invalide"),Toast.LENGTH_LONG).show();}
            }return;
        }
        if(request==SENDER_PROFILE){
            String id=selectedForSend;boolean branch=selectedBranchForSend;selectedForSend=null;selectedBranchForSend=false;
            if(result==RESULT_OK&&data!=null&&data.getData()!=null){
                try(java.io.InputStream in=getContentResolver().openInputStream(data.getData())){offerSignedDocument(id,boundedBytes(in,65536),branch);}
                catch(Exception e){Toast.makeText(this,tr("Invalid profile or selection; reopen the document","Profil ou sélection invalide ; rouvrez le document"),Toast.LENGTH_LONG).show();}
            }return;
        }
        if(request==TRANSFER_PROFILE){
            if(result==RESULT_OK&&data!=null&&data.getData()!=null){
                try(java.io.InputStream in=getContentResolver().openInputStream(data.getData())){receiveSignedBatch(boundedBytes(in,65536));}
                catch(Exception e){Toast.makeText(this,tr("Invalid transfer profile","Profil de transfert invalide"),Toast.LENGTH_LONG).show();}
            }return;
        }
        if(request==BUNDLE_EXPORT){
            try{
                if(result==RESULT_OK&&data!=null&&data.getData()!=null&&pendingSignedBundle!=null){
                    try(OutputStream out=getContentResolver().openOutputStream(data.getData(),"wt")){if(out==null)throw new java.io.IOException("No output");out.write(pendingSignedBundle);}
                    Toast.makeText(this,tr("Signed batch exported","Lot signé exporté"),Toast.LENGTH_SHORT).show();
                }
            }catch(Exception e){Toast.makeText(this,tr("Export failed","Export échoué"),Toast.LENGTH_LONG).show();}
            finally{pendingSignedBundle=null;}return;
        }
        if(request==BUNDLE_IMPORT){
            if(result==RESULT_OK&&data!=null&&data.getData()!=null){
                try(java.io.InputStream in=getContentResolver().openInputStream(data.getData())){
                    byte[] bytes=boundedBytes(in,1048576);
                    new PrivateDialogBuilder(this).setTitle(tr("Import signed batch?","Importer le lot signé ?")).setMessage(tr("Each signature is verified before adding documents. Existing documents are not replaced.","Chaque signature est vérifiée avant l’ajout. Les documents existants ne sont pas remplacés."))
                    .setNegativeButton(tr("Cancel","Annuler"),null).setPositiveButton(tr("Import","Importer"),(d,w)->{
                        try{
                            org.json.JSONObject report=new org.json.JSONObject(NativeCompute.library(getFilesDir(),"import-bundle","",new String(bytes,StandardCharsets.UTF_8)));
                            new PrivateDialogBuilder(this).setMessage(report.getInt("documents")+tr(" verified documents in batch. Missing parents: "," documents vérifiés dans le lot. Parents absents : ")+report.getJSONArray("missing_parents").length()).setPositiveButton("OK",null).show();
                        }catch(Exception e){Toast.makeText(this,tr("Import rejected or storage error","Import refusé ou erreur de stockage"),Toast.LENGTH_LONG).show();}
                    }).show();
                }catch(Exception e){Toast.makeText(this,tr("Invalid batch file","Fichier de lot invalide"),Toast.LENGTH_LONG).show();}
            }return;
        }
        if(request==CAPSULE){
            if(result==RESULT_OK&&data!=null&&data.getData()!=null){
                try(java.io.InputStream in=getContentResolver().openInputStream(data.getData())){
                    byte[] bytes=boundedCapsule(in);org.json.JSONObject doc=NativeCompute.inspect(bytes);
                    new PrivateDialogBuilder(this).setTitle(tr("Save verified signed text?","Enregistrer le texte signé vérifié ?")).setMessage(tr("Adds this signed document without replacing existing knowledge. Duplicates are ignored.","Ajoute ce document signé sans remplacer les connaissances existantes. Les doublons sont ignorés."))
                    .setNegativeButton(tr("Cancel","Annuler"),null).setPositiveButton(tr("Save","Enregistrer"),(d,w)->{
                        try{NativeCompute.library(getFilesDir(),"import","",new String(bytes,StandardCharsets.UTF_8));showCapsule(doc);}
                        catch(Exception e){Toast.makeText(this,tr("Save failed","Enregistrement échoué"),Toast.LENGTH_LONG).show();}
                    }).show();
                }catch(Exception e){Toast.makeText(this,tr("Invalid signed capsule","Capsule signée invalide"),Toast.LENGTH_LONG).show();}
            }return;
        }
        if(request==BACKUP||request==RESTORE){if(result==RESULT_OK){if(request==BACKUP)backupResult(data);else restoreResult(data);}return;}
        if(request==IMPORT){
            if(result==RESULT_OK&&data!=null&&data.getData()!=null){
                try(java.io.InputStream in=getContentResolver().openInputStream(data.getData())){
                    edit(null,DraftImport.read(in));
                }catch(Exception e){Toast.makeText(this,"Import failed: choose a valid small UTF-8 text file",Toast.LENGTH_LONG).show();}
            }
            return;
        }
        if(request!=EXPORT)return;
        try{
            if(result==RESULT_OK&&data!=null&&data.getData()!=null&&pendingExport!=null){
                try(OutputStream out=getContentResolver().openOutputStream(data.getData(),"wt")){
                    if(out==null)throw new java.io.IOException("No output");
                    out.write(pendingExport.getBytes(StandardCharsets.UTF_8));
                }
                Toast.makeText(this,"Draft exported",Toast.LENGTH_SHORT).show();
            }
        }catch(Exception e){Toast.makeText(this,"Export failed",Toast.LENGTH_LONG).show();}
        finally{pendingExport=null;}
    }
    @Override public void onBackPressed(){if(locallyLocked()){super.onBackPressed();}else if(editing){leaveEditor();}else super.onBackPressed();}
    @Override protected void onDestroy(){if(store!=null)store.close();super.onDestroy();}
}
