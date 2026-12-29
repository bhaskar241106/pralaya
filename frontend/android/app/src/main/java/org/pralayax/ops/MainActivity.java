package org.pralayax.ops;

import android.Manifest;
import android.content.pm.PackageManager;
import android.os.Bundle;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.view.WindowManager;
import android.webkit.JavascriptInterface;
import androidx.core.app.ActivityCompat;
import androidx.core.content.ContextCompat;
import com.getcapacitor.BridgeActivity;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

public class MainActivity extends BridgeActivity {
    private static final int PERMISSION_REQUEST_CODE = 1001;
    private DeviceVoice voice;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        // Hands-free use: Android stops the microphone when the screen turns off.
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        voice = new DeviceVoice();
        getBridge().getWebView().addJavascriptInterface(voice, "PralayaVoice");
        requestOperationalPermissions();
    }

    @Override
    public void onDestroy() {
        voice.engine.shutdown();
        super.onDestroy();
    }

    /** Lets the page speak through Android, which also works with no connection. */
    private class DeviceVoice extends UtteranceProgressListener {
        private volatile boolean ready = false;
        private volatile boolean speaking = false;
        private final TextToSpeech engine = new TextToSpeech(
            MainActivity.this,
            (status) -> ready = status == TextToSpeech.SUCCESS
        );

        DeviceVoice() {
            engine.setOnUtteranceProgressListener(this);
        }

        @JavascriptInterface
        public boolean canSpeak(String lang) {
            return ready
                && engine.isLanguageAvailable(Locale.forLanguageTag(lang)) >= TextToSpeech.LANG_AVAILABLE;
        }

        @JavascriptInterface
        public void speak(String text, String lang) {
            if (!ready) return;
            engine.setLanguage(Locale.forLanguageTag(lang));
            speaking = engine.speak(text, TextToSpeech.QUEUE_FLUSH, null, "reply") == TextToSpeech.SUCCESS;
        }

        @JavascriptInterface
        public boolean isSpeaking() {
            return speaking;
        }

        @JavascriptInterface
        public void stop() {
            speaking = false;
            engine.stop();
        }

        @Override
        public void onStart(String id) {}

        @Override
        public void onDone(String id) {
            speaking = false;
        }

        @Override
        public void onError(String id) {
            speaking = false;
        }
    }

    private void requestOperationalPermissions() {
        String[] required = new String[] {
            Manifest.permission.RECORD_AUDIO,
            Manifest.permission.ACCESS_FINE_LOCATION,
            Manifest.permission.ACCESS_COARSE_LOCATION
        };
        List<String> missing = new ArrayList<>();
        for (String perm : required) {
            if (ContextCompat.checkSelfPermission(this, perm) != PackageManager.PERMISSION_GRANTED) {
                missing.add(perm);
            }
        }
        if (!missing.isEmpty()) {
            ActivityCompat.requestPermissions(
                this,
                missing.toArray(new String[0]),
                PERMISSION_REQUEST_CODE
            );
        }
    }
}
