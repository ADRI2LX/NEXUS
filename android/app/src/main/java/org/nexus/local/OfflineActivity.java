package org.nexus.local;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.Typeface;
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
    private void screen(){
        root=column();root.setBackgroundColor(Color.rgb(13,19,28));
        ScrollView scroll=new ScrollView(this);scroll.setFillViewport(true);
        if(Build.VERSION.SDK_INT>=35){
            scroll.setOnApplyWindowInsetsListener((view,insets)->{
                android.graphics.Insets bars=insets.getInsets(WindowInsets.Type.systemBars()|WindowInsets.Type.displayCutout());
                view.setPadding(bars.left,bars.top,bars.right,bars.bottom);
                return insets;
            });
        }
        scroll.addView(root);setContentView(scroll);scroll.requestApplyInsets();
    }
    private void text(LinearLayout box,String value,int size){
        TextView t=new TextView(this);t.setText(value);t.setTextSize(size);t.setTextColor(size>=24?Color.rgb(121,223,190):Color.rgb(233,240,247));if(size>=24)t.setTypeface(null,Typeface.BOLD);t.setPadding(0,pad/2,0,pad/2);box.addView(t);
    }
    private void button(LinearLayout box,String label,Runnable action){
        Button b=new Button(this);b.setText(label);b.setAllCaps(false);b.setTextColor(Color.rgb(233,240,247));b.setBackground(background(Color.rgb(35,54,68),12));b.setMinHeight(dp(48));b.setPadding(dp(12),dp(8),dp(12),dp(8));b.setOnClickListener(v->action.run());LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,ViewGroup.LayoutParams.WRAP_CONTENT);lp.setMargins(0,dp(5),0,dp(5));box.addView(b,lp);
    }
    private EditText field(LinearLayout box,String hint,String value,int max){
        EditText e=new EditText(this);e.setHint(hint);e.setText(value);e.setFilters(new InputFilter[]{new InputFilter.LengthFilter(max)});box.addView(e);return e;
    }
    private void home(){
        screen();text(root,tr("NEXUS · Offline library","NEXUS · Bibliothèque"),24);
        text(root,tr("Private drafts · Offline · Unsigned","Brouillons privés · Hors ligne · Non signés"),14);
        button(root,tr("New draft","Nouveau document"),()->edit(null));
        button(root,tr("Import UTF-8 text","Importer un texte UTF-8"),()->{
            Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("text/plain").addCategory(Intent.CATEGORY_OPENABLE);
            startActivityForResult(i,IMPORT);
        });
        button(root,tr("Connect to full NEXUS engine","Connecter le moteur NEXUS"),()->startActivity(new Intent(this,MainActivity.class)));
        query=field(root,tr("Search drafts","Rechercher un document"),"",200);query.setSingleLine(true);
        button(root,tr("Search","Rechercher"),this::refresh);
        results=new LinearLayout(this);results.setOrientation(LinearLayout.VERTICAL);root.addView(results);
        refresh();
    }
    private void refresh(){
        results.removeAllViews();
        try{
            java.util.List<DraftStore.Draft> list=store.search(query.getText().toString());
            text(results,list.isEmpty()?tr("No documents found. Create or import a draft.","Aucun document. Crée ou importe un brouillon."):list.size()+tr(" results (up to 100)"," résultats (100 max.)"),14);
            for(DraftStore.Draft d:list){
                button(results,d.title,()->edit(d));
            }
        }catch(RuntimeException e){diagnostic("Read drafts",e);text(results,tr("Unable to read local drafts","Lecture des documents impossible")+" ("+e.getClass().getSimpleName()+")",14);button(results,tr("Retry","Réessayer"),this::refresh);}
    }
    private void edit(DraftStore.Draft draft){edit(draft,"");}
    private void edit(DraftStore.Draft draft,String imported){
        screen();text(root,draft==null?tr("New draft","Nouveau document"):tr("Edit draft","Modifier le document"),24);
        EditText title=field(root,tr("Title","Titre"),draft==null?"":draft.title,DraftRules.MAX_TITLE);title.setSingleLine(true);
        EditText body=field(root,tr("Knowledge text","Contenu"),draft==null?imported:draft.text,DraftRules.MAX_TEXT);
        body.setMinLines(8);body.setGravity(android.view.Gravity.TOP);
        button(root,tr("Save draft","Enregistrer"),()->{
            try{store.save(draft==null?0:draft.id,title.getText().toString(),body.getText().toString());home();}
            catch(RuntimeException e){diagnostic("Save draft",e);Toast.makeText(this,tr("Unable to save","Enregistrement impossible")+" ("+e.getClass().getSimpleName()+")",Toast.LENGTH_LONG).show();}
        });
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
    @Override protected void onDestroy(){if(store!=null)store.close();super.onDestroy();}
}
