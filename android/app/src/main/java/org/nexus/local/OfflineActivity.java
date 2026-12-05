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

public final class OfflineActivity extends Activity {
    private DraftStore store;
    private LinearLayout root,results;
    private EditText query;
    private String pendingExport;
    private static final int EXPORT=41, IMPORT=42;
    private int pad;
    private LinearLayout frame;
    private boolean editing;
    private static final int BG=0xff0b141b, PANEL=0xff14232e, LINE=0xff2a404a, INK=0xffedf5f6, MUTED=0xffa3b7bf, ACCENT=0xff86e6c6;
    private boolean french(){return java.util.Locale.getDefault().getLanguage().equals("fr");}
    private String tr(String en,String fr){return french()?fr:en;}
    private int dp(int n){return (int)(n*getResources().getDisplayMetrics().density+0.5f);}
    private GradientDrawable background(int color,int radius){GradientDrawable d=new GradientDrawable();d.setColor(color);d.setCornerRadius(dp(radius));return d;}
    private void diagnostic(String action,RuntimeException e){Log.e("NEXUS",action+": "+e.getClass().getSimpleName());}
    @Override public void onCreate(Bundle saved){
        super.onCreate(saved);
        store=new DraftStore(this);
        pad=(int)(12*getResources().getDisplayMetrics().density);
        if(saved!=null)pendingExport=saved.getString("export");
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
        LinearLayout c=column();c.setPadding(dp(16),dp(14),dp(16),dp(14));c.setBackground(surface(PANEL,18,LINE));
        LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(-1,-2);p.setMargins(0,dp(6),0,dp(10));parent.addView(c,p);return c;
    }
    private TextView label(LinearLayout parent,String value,int size,int color,boolean bold){
        TextView t=new TextView(this);t.setText(value);t.setTextSize(size);t.setTextColor(color);if(bold)t.setTypeface(null,Typeface.BOLD);
        t.setPadding(0,dp(3),0,dp(3));parent.addView(t,new LinearLayout.LayoutParams(-1,-2));return t;
    }
    private Button action(String value,boolean primary,Runnable click){
        Button b=new Button(this);b.setText(value);b.setTextSize(14);b.setAllCaps(false);b.setTypeface(null,Typeface.BOLD);
        b.setTextColor(primary?BG:INK);b.setMinHeight(dp(48));b.setMinimumHeight(dp(48));b.setPadding(dp(12),dp(8),dp(12),dp(8));
        b.setBackground(new RippleDrawable(ColorStateList.valueOf(0x3379dfbe),surface(primary?ACCENT:PANEL,12,primary?0:LINE),null));b.setOnClickListener(v->click.run());return b;
    }
    private void pair(LinearLayout parent,String first,Runnable a,String second,Runnable b){
        LinearLayout r=row(parent);
        LinearLayout.LayoutParams left=new LinearLayout.LayoutParams(0,-2,1);left.setMargins(0,dp(4),dp(5),dp(4));
        LinearLayout.LayoutParams right=new LinearLayout.LayoutParams(0,-2,1);right.setMargins(dp(5),dp(4),0,dp(4));
        r.addView(action(first,true,a),left);r.addView(action(second,false,b),right);
    }
    private void screen(){
        frame=new LinearLayout(this);frame.setOrientation(LinearLayout.VERTICAL);frame.setBackgroundColor(BG);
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
        EditText e=new EditText(this);e.setHint(hint);e.setHintTextColor(MUTED);e.setTextColor(INK);e.setTextSize(16);e.setText(value);e.setFilters(new InputFilter[]{new InputFilter.LengthFilter(max)});e.setPadding(dp(14),dp(12),dp(14),dp(12));e.setBackground(surface(PANEL,12,LINE));LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,-2);lp.setMargins(0,dp(6),0,dp(8));box.addView(e,lp);return e;
    }
    private void importText(){
        Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("text/plain").addCategory(Intent.CATEGORY_OPENABLE);
        startActivityForResult(i,IMPORT);
    }
    private void navigation(){
        LinearLayout nav=new LinearLayout(this);nav.setOrientation(LinearLayout.HORIZONTAL);nav.setPadding(dp(12),dp(8),dp(12),dp(8));nav.setBackgroundColor(PANEL);
        String[] names={tr("Library","Bibliothèque"),tr("Create","Créer"),tr("Engine","Moteur")};
        Runnable[] actions={this::home,()->edit(null),()->startActivity(new Intent(this,MainActivity.class))};
        for(int i=0;i<3;i++){Button b=action(names[i],i==0,actions[i]);LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(0,-2,1);p.setMargins(dp(3),0,dp(3),0);nav.addView(b,p);}
        frame.addView(nav,new LinearLayout.LayoutParams(-1,-2));
    }
    private void home(){
        editing=false;screen();
        label(root,"N E X U S",23,ACCENT,true);
        label(root,tr("PERSONAL WORKSPACE","ESPACE PERSONNEL"),11,MUTED,true);
        LinearLayout hero=card(root);hero.setBackground(surface(0xff16372f,20,0xff386451));
        label(hero,tr("Your knowledge,","Vos connaissances,"),26,INK,true);
        label(hero,tr("wherever you go.","partout avec vous."),26,ACCENT,true);
        label(hero,tr("Offline workspace · private unsigned drafts","Espace hors ligne · brouillons privés non signés"),13,0xffc5dbd2,false);
        pair(hero,tr("+ New draft","+ Nouveau"),()->edit(null),tr("Import text","Importer"),this::importText);
        label(root,tr("Your library","Votre bibliothèque"),20,INK,true);
        query=field(root,tr("Search title or content","Rechercher un titre ou contenu"),"",200);query.setSingleLine(true);query.setImeOptions(EditorInfo.IME_ACTION_SEARCH);
        query.setOnEditorActionListener((v,id,event)->{if(id==EditorInfo.IME_ACTION_SEARCH){refresh();((InputMethodManager)getSystemService(Context.INPUT_METHOD_SERVICE)).hideSoftInputFromWindow(query.getWindowToken(),0);return true;}return false;});
        button(root,tr("Search","Rechercher"),this::refresh);
        results=new LinearLayout(this);results.setOrientation(LinearLayout.VERTICAL);root.addView(results);
        refresh();navigation();
    }
    private void refresh(){
        results.removeAllViews();
        try{
            java.util.List<DraftStore.Draft> list=store.search(query.getText().toString());
            label(results,list.size()+tr(" results · up to 100"," résultats · 100 max."),12,MUTED,true);
            if(list.isEmpty()){
                LinearLayout empty=card(results);
                label(empty,tr("A space to build knowledge","Un espace pour vos idées"),19,INK,true);
                label(empty,tr("Create or import a draft to get started.","Créez ou importez un document pour commencer."),14,MUTED,false);
            }
            for(DraftStore.Draft d:list){
                LinearLayout item=card(results);
                label(item,tr("LOCAL DRAFT","BROUILLON LOCAL"),11,ACCENT,true);
                label(item,d.title,18,INK,true);
                String snippet=d.text.replaceAll("\\s+"," ").trim();if(snippet.length()>140)snippet=snippet.substring(0,140)+"…";
                label(item,snippet,14,MUTED,false);
                button(item,tr("Open document","Ouvrir le document"),()->edit(d));
            }
        }catch(RuntimeException e){
            diagnostic("Read drafts",e);LinearLayout error=card(results);
            label(error,tr("Library unavailable","Bibliothèque indisponible"),18,INK,true);
            label(error,e.getClass().getSimpleName(),13,MUTED,false);button(error,tr("Retry","Réessayer"),this::refresh);
        }
    }
    private void edit(DraftStore.Draft draft){edit(draft,"");}
    private void edit(DraftStore.Draft draft,String imported){
        editing=true;screen();label(root,"N E X U S  /  "+tr("EDITOR","ÉDITEUR"),12,ACCENT,true);label(root,draft==null?tr("New draft","Nouveau document"):tr("Edit draft","Modifier le document"),26,INK,true);label(root,tr("Private local draft · not digitally signed","Brouillon local privé · non signé"),13,MUTED,false);
        EditText title=field(root,tr("Title","Titre"),draft==null?"":draft.title,DraftRules.MAX_TITLE);title.setSingleLine(true);
        EditText body=field(root,tr("Knowledge text","Contenu"),draft==null?imported:draft.text,DraftRules.MAX_TEXT);
        body.setMinLines(8);body.setGravity(android.view.Gravity.TOP);
        root.addView(action(tr("Save draft","Enregistrer"),true,()->{
            try{store.save(draft==null?0:draft.id,title.getText().toString(),body.getText().toString());home();}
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
            button(root,tr("Delete saved draft","Supprimer le document enregistré"),()->new AlertDialog.Builder(this).setTitle("Delete draft?")
                .setMessage("This removes the local database entry, not any exported copies.")
                .setNegativeButton("Cancel",null).setPositiveButton("Delete",(dialog,which)->{store.remove(draft.id);home();}).show());
        }
        button(root,tr("Cancel / library","Retour à la bibliothèque"),this::home);
    }
    @Override protected void onSaveInstanceState(Bundle out){super.onSaveInstanceState(out);out.putString("export",pendingExport);}
    @Override protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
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
    @Override public void onBackPressed(){if(editing){home();}else super.onBackPressed();}
    @Override protected void onDestroy(){if(store!=null)store.close();super.onDestroy();}
}
