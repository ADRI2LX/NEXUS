package org.nexus.local;
import android.os.Bundle;
import android.widget.EditText;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.SQLiteMode;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=34)
@SQLiteMode(SQLiteMode.Mode.NATIVE)
public class EditorStateTest {
    @Test public void restoresUnsavedEditorAfterRecreation(){
        Bundle state=new Bundle();
        state.putBoolean("editing",true);
        state.putString("title","Research notes");
        state.putString("body","Unsaved discovery");
        ActivityController<OfflineActivity> ctl=Robolectric.buildActivity(OfflineActivity.class).create(state).start().resume();
        OfflineActivity activity=ctl.get();
        assertEquals("Research notes",((EditText)activity.findViewById(0x100001)).getText().toString());
        ((EditText)activity.findViewById(0x100002)).setText("Revised unsaved text");
        Bundle saved=new Bundle();
        ctl.pause().saveInstanceState(saved).stop().destroy();
        ActivityController<OfflineActivity> recreated=Robolectric.buildActivity(OfflineActivity.class).create(saved).start().resume();
        assertEquals("Revised unsaved text",((EditText)recreated.get().findViewById(0x100002)).getText().toString());
        recreated.pause().stop().destroy();
    }
}
