package demo.service;

public class CryptoUtil {

    public String sign(String payload) {
        return Integer.toHexString(payload.hashCode());
    }
}
