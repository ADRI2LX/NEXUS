package org.nexus.local;
import org.junit.Test;
import static org.junit.Assert.*;

public class LocalAuthStateTest {
    @Test public void disabledThenEnabledRequiresFreshAuthentication(){
        LocalAuthState state=new LocalAuthState(false);
        assertFalse(state.locked());assertEquals(0,state.begin());
        state.setEnabled(true);assertTrue(state.locked());
        long token=state.begin();assertTrue(token>0);assertEquals(0,state.begin());
        assertTrue(state.finish(token,true));assertFalse(state.locked());
        state.lock();assertTrue(state.locked());
    }
    @Test public void staleOrCancelledResultCannotUnlock(){
        LocalAuthState state=new LocalAuthState(true);
        long old=state.begin();state.lock();long fresh=state.begin();
        assertFalse(state.finish(old,true));assertTrue(state.locked());
        assertFalse(state.finish(fresh,false));assertTrue(state.locked());
        assertTrue(state.finish(state.begin(),true));assertFalse(state.locked());
    }
    @Test public void preferenceChangeAndIndependentActivities(){
        LocalAuthState first=new LocalAuthState(true),second=new LocalAuthState(true);
        assertTrue(first.finish(first.begin(),true));assertTrue(second.locked());
        long token=second.begin();second.setEnabled(false);second.setEnabled(true);
        assertFalse(second.finish(token,true));assertTrue(second.locked());
    }
}
