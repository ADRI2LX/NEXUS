package org.nexus.local;
final class DraftRules {
    static final int MAX_TITLE=200, MAX_TEXT=32768;
    static boolean valid(String title,String text){
        return title!=null && text!=null && !title.trim().isEmpty() && !text.trim().isEmpty()
            && title.length()<=MAX_TITLE && text.length()<=MAX_TEXT && title.indexOf(0)<0 && text.indexOf(0)<0;
    }
    static String pattern(String query){
        if(query==null||query.length()>200)throw new IllegalArgumentException("query limit");
        return "%"+query.replace("\\","\\\\").replace("%","\\%").replace("_","\\_")+"%";
    }
    private DraftRules(){}
}
