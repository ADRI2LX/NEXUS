package org.nexus.local;

import java.net.URI;

final class LocalUrl {
    static final String HOME = "http://127.0.0.1:8080/";
    static boolean allowed(String value) {
        try {
            URI u = URI.create(value);
            return !u.isOpaque() && "http".equals(u.getScheme())
                && "127.0.0.1".equals(u.getHost()) && u.getPort() == 8080
                && u.getRawUserInfo() == null;
        } catch (IllegalArgumentException | NullPointerException e) {
            return false;
        }
    }
    private LocalUrl() {}
}
