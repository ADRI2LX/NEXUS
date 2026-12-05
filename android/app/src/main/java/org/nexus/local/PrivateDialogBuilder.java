package org.nexus.local;
import android.app.AlertDialog;
import android.content.Context;
import android.view.Window;
import android.view.WindowManager;

/** Apply the privacy flag to dialog windows as well as the owning activity. */
final class PrivateDialogBuilder extends AlertDialog.Builder {
    private final Context owner;
    PrivateDialogBuilder(Context context){super(context);owner=context;}
    @Override public AlertDialog create(){
        AlertDialog dialog=super.create();
        Window window=dialog.getWindow();
        if(window!=null)window.addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        if(owner instanceof PrivateActivity)((PrivateActivity)owner).registerPrivateDialog(dialog);
        return dialog;
    }
    @Override public AlertDialog show(){
        AlertDialog dialog=create();dialog.show();return dialog;
    }
}
