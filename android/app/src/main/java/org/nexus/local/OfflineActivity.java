package org.nexus.local;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.graphics.Color;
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
        root=column();root.setBackgroundColor(Color.rgb(13,19,28));root.setFitsSystemWindows(true);
        ScrollView scroll=new ScrollView(this);scroll.setFillViewport(true);scroll.addView(root);setContentView(scroll);
    }
    private void text(LinearLayout box,String value,int size){
        TextView t=new TextView(this);t.setText(value);t.setTextSize(size);t.setTextColor(Color.rgb(233,240,247));t.setPadding(0,pad/2,0,pad/2);box.addView(t);
    }
    private void button(LinearLayout box,String label,Runnable action){
        Button b=new Button(this);b.setText(label);b.setOnClickListener(v->action.run());box.addView(b);
    }
    private EditText field(LinearLayout box,String hint,String value,int max){
        EditText e=new EditText(this);e.setHint(hint);e.setText(value);e.setFilters(new InputFilter[]{new InputFilter.LengthFilter(max)});box.addView(e);return e;
    }
    private void home(){
        screen();text(root,"NEXUS · Offline library",24);
        text(root,"Private local drafts. No Termux or Internet needed. Drafts are not signed NEXUS revisions.",14);
        button(root,"New draft",()->edit(null));
        button(root,"Import UTF-8 text",()->{
            Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("text/plain").addCategory(Intent.CATEGORY_OPENABLE);
            startActivityForResult(i,IMPORT);
        });
        button(root,"Connect to full NEXUS engine",()->startActivity(new Intent(this,MainActivity.class)));
        query=field(root,"Search drafts","",200);query.setSingleLine(true);
        button(root,"Search",this::refresh);
        results=new LinearLayout(this);results.setOrientation(LinearLayout.VERTICAL);root.addView(results);
        refresh();
    }
    private void refresh(){
        results.removeAllViews();
        try{
            java.util.List<DraftStore.Draft> list=store.search(query.getText().toString());
            text(results,list.size()+" results (up to 100)",14);
            for(DraftStore.Draft d:list){
                button(results,d.title,()->edit(d));
            }
        }catch(RuntimeException e){text(results,"Unable to read local drafts",14);}
    }
    private void edit(DraftStore.Draft draft){edit(draft,"");}
    private void edit(DraftStore.Draft draft,String imported){
        screen();text(root,draft==null?"New draft":"Edit draft",24);
        EditText title=field(root,"Title",draft==null?"":draft.title,DraftRules.MAX_TITLE);title.setSingleLine(true);
        EditText body=field(root,"Knowledge text",draft==null?imported:draft.text,DraftRules.MAX_TEXT);
        body.setMinLines(8);body.setGravity(android.view.Gravity.TOP);
        button(root,"Save draft",()->{
            try{store.save(draft==null?0:draft.id,title.getText().toString(),body.getText().toString());home();}
            catch(RuntimeException e){Toast.makeText(this,"Unable to save: check text and storage limits",Toast.LENGTH_LONG).show();}
        });
        if(draft!=null){
            button(root,"Export saved draft as text",()->{
                pendingExport=draft.title+"\n\n"+draft.text;
                Intent i=new Intent(Intent.ACTION_CREATE_DOCUMENT).setType("text/plain").addCategory(Intent.CATEGORY_OPENABLE);
                i.putExtra(Intent.EXTRA_TITLE,"nexus-draft.txt");startActivityForResult(i,EXPORT);
            });
            button(root,"Share saved draft",()->{
                Intent i=new Intent(Intent.ACTION_SEND).setType("text/plain");
                i.putExtra(Intent.EXTRA_TEXT,draft.title+"\n\n"+draft.text);
                startActivity(Intent.createChooser(i,"Share draft with an app you trust"));
            });
            button(root,"Delete saved draft",()->new AlertDialog.Builder(this).setTitle("Delete draft?")
                .setMessage("This removes the local database entry, not any exported copies.")
                .setNegativeButton("Cancel",null).setPositiveButton("Delete",(dialog,which)->{store.remove(draft.id);home();}).show());
        }
        button(root,"Cancel / library",this::home);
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
