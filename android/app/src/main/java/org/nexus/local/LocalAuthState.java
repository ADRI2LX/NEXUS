package org.nexus.local;

/** One activity session; obsolete results cannot authorize a new session. */
final class LocalAuthState {
    private boolean enabled,authorized;
    private long generation,pending;
    LocalAuthState(boolean enabled){this.enabled=enabled;}
    boolean enabled(){return enabled;}
    boolean locked(){return enabled&&!authorized;}
    boolean pending(){return pending!=0;}
    void setEnabled(boolean value){if(enabled!=value){enabled=value;lock();}}
    long begin(){
        if(!locked()||pending())return 0;
        pending=++generation;return pending;
    }
    boolean finish(long token,boolean success){
        if(!enabled||token==0||token!=pending)return false;
        pending=0;authorized=success;
        return success;
    }
    void lock(){authorized=false;pending=0;generation++;}
}
