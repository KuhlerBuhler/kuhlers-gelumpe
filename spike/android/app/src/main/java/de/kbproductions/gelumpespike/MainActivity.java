package de.kbproductions.gelumpespike;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.webkit.WebView;

public class MainActivity extends Activity {
    // The origin is the one of the Tauri window, so the emulator service's own origin check is part of the test.
    private static final String PAGE = "<!doctype html><meta name=viewport content='width=device-width'>"
        + "<body style='font:14px monospace;padding:48px 12px;white-space:pre-wrap;overflow-wrap:anywhere'>Startet ..."
        + "<script>const show=t=>document.body.textContent=t;"
        + "async function go(){let r;try{r=await(await fetch('http://127.0.0.1:8741/report')).json()}"
        + "catch(e){show('Kein Kontakt zum Dienst: '+e+'\\nHerkunft '+location.origin);return setTimeout(go,1000)}"
        + "let s='wartet';if(r.server){try{const a=await fetch('http://127.0.0.1:'+r.server.port+'/status',{headers:{'X-Emu-Token':r.server.token}});s=a.status+' '+(await a.text()).slice(0,200)}catch(e){s='Fehler '+e}}"
        + "fetch('http://127.0.0.1:8741/page?'+encodeURIComponent('Herkunft '+location.origin+', Emulator-Dienst: '+s)).catch(()=>{});"
        + "show('Herkunft '+location.origin+'\\nEmulator-Dienst: '+s+'\\n\\n'+r.steps.map(x=>(x.ok?'OK   ':'FEHLT ')+x.name+'\\n     '+x.detail).join('\\n'));"
        + "if(!r.done||!r.server)setTimeout(go,1000)}go()</script>";

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        if (android.os.Build.VERSION.SDK_INT >= 33) requestPermissions(new String[] {"android.permission.POST_NOTIFICATIONS"}, 1);
        if (android.os.Build.VERSION.SDK_INT >= 26) startForegroundService(new Intent(this, EmulatorService.class));
        WebView view = new WebView(this);
        view.getSettings().setJavaScriptEnabled(true);
        setContentView(view);
        view.loadDataWithBaseURL("http://tauri.localhost/", PAGE, "text/html", "utf-8", null);
    }
}
