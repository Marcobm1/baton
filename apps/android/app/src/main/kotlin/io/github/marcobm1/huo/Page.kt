package io.github.marcobm1.huo

import android.annotation.SuppressLint
import android.graphics.Bitmap
import android.graphics.Color
import android.net.Uri
import android.net.http.SslError
import android.util.Log
import android.webkit.PermissionRequest
import android.webkit.RenderProcessGoneDetail
import android.webkit.SslErrorHandler
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.webkit.JavaScriptReplyProxy
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import io.github.marcobm1.huo.core.Address
import io.github.marcobm1.huo.core.Bridge
import io.github.marcobm1.huo.core.Links
import io.github.marcobm1.huo.core.Said

/** What the page needs from the screen that holds it. */
interface Screen {
    fun said(message: Said)
    /** A page of Huo has loaded: [link] is its address without the origin. */
    fun loaded(link: String)
    fun moved()
    fun silent(why: Health)
    fun outside(url: String)
    fun deep(url: String)
    fun choose(wants: WebChromeClient.FileChooserParams, give: ValueCallback<Array<Uri>>): Boolean
    fun microphone(request: PermissionRequest)
    fun died()
}

/** The WebView with Huo's pages. It opens [address] and nothing else, and the page gets no more power than docs/apps.md says. */
@SuppressLint("SetJavaScriptEnabled")
class Page(private val activity: MainActivity, val address: Address, private val screen: Screen) {
    val view = WebView(activity)
    @Volatile var shared: Shared? = null
    private var reply: JavaScriptReplyProxy? = null

    init {
        WebView.setWebContentsDebuggingEnabled(BuildConfig.DEBUG)
        view.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            allowFileAccess = false
            allowContentAccess = false
            mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
            javaScriptCanOpenWindowsAutomatically = false
            setSupportMultipleWindows(false)
            setGeolocationEnabled(false)
            // Only his own Huo opens here: Google's list of bad sites has nothing to say about it, nor needs to hear of it.
            safeBrowsingEnabled = false
            mediaPlaybackRequiresUserGesture = false        // reading an answer aloud begins when its sound arrives
            builtInZoomControls = true
            displayZoomControls = false
            if ("HuoApp/" !in userAgentString) userAgentString += " HuoApp/${BuildConfig.VERSION_NAME}"
        }
        Store(activity).agent = view.settings.userAgentString
        zoom()
        view.setBackgroundColor(Color.TRANSPARENT)          // the screen's own colour until the page paints
        view.webViewClient = Client()
        view.webChromeClient = Chrome()
        view.setDownloadListener { url, agent, disposition, type, _ ->
            when {
                address.owns(url) -> Saver.fetch(activity, url, agent, disposition, type)
                url.startsWith("blob:") || url.startsWith("data:") -> Log.w(TAG, "a file of the page that its own script did not hand over")
                else -> screen.outside(url)
            }
        }
        bridge()
    }

    /** The size of letters he chose in Android. */
    fun zoom() { view.settings.textZoom = (100 * activity.resources.configuration.fontScale).toInt() }

    private fun bridge() {
        val own = setOf(address.origin)
        if (WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) {
            WebViewCompat.addWebMessageListener(view, "HuoShell", own) { _, message, from, main, answer ->
                val said = if (main && address.owns(from.toString())) Bridge.read(message.data) else null
                if (said == Said.Hello) {
                    reply = answer
                    tell()
                } else if (said != null) {
                    screen.said(said)
                }
            }
            if (WebViewFeature.isFeatureSupported(WebViewFeature.DOCUMENT_START_SCRIPT)) {
                WebViewCompat.addWebMessageListener(view, "HuoShellSave", own) { _, message, from, main, _ ->
                    if (main && address.owns(from.toString())) Saver.keep(activity, message.data)
                }
                WebViewCompat.addDocumentStartJavaScript(view, Saver.SCRIPT, own)
            }
        } else {
            Log.w(TAG, "this WebView is too old for the messages of the page: Huo works as in a browser")
        }
    }

    /** The app's state, to the page that said hello. */
    fun tell() {
        @SuppressLint("RequiresFeature")                    // there is no one to answer without the feature
        if (reply != null) reply?.postMessage(Bridge.state(BuildConfig.VERSION_NAME, Updater.state))
    }

    fun open(link: String) = view.loadUrl(address.url(link))

    val link: String get() = address.link(view.url)

    /** The last page of Huo it was at: what opens again if its process ends. */
    var last = ""
        private set

    fun close() {
        reply = null
        view.stopLoading()
        view.destroy()
    }

    private inner class Client : WebViewClient() {
        private var failed = false
        private var again = false

        override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
            val url = request.url.toString()
            // A frame inside the page (an agent's drawing) moves by itself; it cannot move the page, nor open an app.
            if (!request.isForMainFrame) return Address.of(url) == null
            when (Links.way(url, address)) {
                Links.Way.HERE -> return false
                Links.Way.OUTSIDE -> screen.outside(url)
                Links.Way.DEEP -> screen.deep(url)
                Links.Way.NOWHERE -> Log.w(TAG, "a link that goes nowhere: ${request.url.scheme}")
            }
            return true
        }

        override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? {
            val link = address.link(request.url.toString())
            return if (link.isEmpty()) null else shared?.file(activity.contentResolver, link)
        }

        override fun onPageStarted(view: WebView, url: String, favicon: Bitmap?) {
            failed = false
            if (Links.tookShare(address.link(url))) shared = null           // here and not at the end: the page cleans its address
            if (url != "about:blank" && !address.owns(url)) {       // a form that ended somewhere else
                view.stopLoading()
                if (Links.way(url, address) == Links.Way.OUTSIDE) screen.outside(url)
            }
        }

        override fun onPageFinished(view: WebView, url: String) {
            if (failed || !address.owns(url)) return
            // Huo's service worker answers with a page of its own when Huo is not there: to this side it is a page like
            // any other but for its number. Then Huo itself is asked, and if it is silent the app says so.
            view.evaluateJavascript("(performance.getEntriesByType('navigation')[0] || {}).responseStatus || 0") { status ->
                if (status in GATEWAY) lost() else { again = false; screen.loaded(address.link(url)) }
            }
        }

        override fun doUpdateVisitedHistory(view: WebView, url: String, isReload: Boolean) {
            address.link(url).let { if (it.isNotEmpty()) last = it }
            screen.moved()
        }

        override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
            if (!request.isForMainFrame) return
            Log.i(TAG, "the page did not load: ${error.errorCode}")
            lost()
        }

        override fun onReceivedHttpError(view: WebView, request: WebResourceRequest, response: WebResourceResponse) {
            val own = response.responseHeaders.orEmpty().keys.any { it.equals("X-Huo", ignoreCase = true) }
            if (request.isForMainFrame && response.statusCode.toString() in GATEWAY && !own) lost()
        }

        @SuppressLint("WebViewClientOnReceivedSslError")            // it never goes on
        override fun onReceivedSslError(view: WebView, handler: SslErrorHandler, error: SslError) {
            handler.cancel()
            if (address.owns(error.url)) { failed = true; screen.silent(Health.NOT_SAFE) }
        }

        /** It did not load. If Huo answers now, once more; if that fails too, what there is stays: it is Huo's own page of an error. */
        private fun lost() {
            failed = true
            Work.aside("asking Huo whether it is there") {
                val why = Health.check(address)
                Work.screen {
                    when {
                        why != Health.GOOD -> screen.silent(why)
                        again -> { again = false; screen.loaded(link) }
                        else -> { again = true; view.reload() }
                    }
                }
            }
        }

        override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
            Log.e(TAG, "the page's process ended" + if (detail.didCrash()) " by a failure" else ": Android needed the memory")
            screen.died()
            return true
        }
    }

    private inner class Chrome : WebChromeClient() {
        override fun onShowFileChooser(view: WebView, give: ValueCallback<Array<Uri>>, wants: FileChooserParams): Boolean = screen.choose(wants, give)

        override fun onPermissionRequest(request: PermissionRequest) {
            val sound = request.resources.contentEquals(arrayOf(PermissionRequest.RESOURCE_AUDIO_CAPTURE))
            if (sound && address.owns(request.origin.toString())) screen.microphone(request) else request.deny()
        }
    }

    private companion object {
        val GATEWAY = setOf("502", "503", "504")
    }
}
