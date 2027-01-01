package com.audiobookshelf.app.plugins

import android.app.ActivityManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.app.job.JobService
import android.content.BroadcastReceiver
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.SharedPreferences
import android.content.pm.PackageInstaller
import android.media.AudioManager
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.util.Log
import androidx.core.app.NotificationCompat
import com.audiobookshelf.app.MainActivity
import com.audiobookshelf.app.R
import com.audiobookshelf.app.services.DownloadService
import com.getcapacitor.JSObject
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.CapacitorPlugin
import java.io.File
import java.io.FileNotFoundException
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
import java.util.Locale
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import org.json.JSONArray
import org.json.JSONObject

/**
 * Updates of the app itself, because it does not come from a store: finds the newest release on
 * GitHub, downloads it, compares the SHA-256 and hands it to Android. Android installs it only if
 * it is signed with the key of the app that is already there.
 */
object FreeLibraryUpdates {
  private const val TAG = "FreeLibraryUpdates"
  private const val CHANNEL = "free_library_updates"
  private const val NOTIFICATION = 7301
  const val JOB_CHECK = 7302
  private const val JOB_LATER = 7303
  /** What a tap on a notification opens: "update", the window, or "settings" */
  const val OPEN = "freeLibraryOpen"
  /** When the notification was made: a tap on it works once */
  const val MADE = "freeLibraryMade"

  /** What went wrong, in the words of the strings FreeLibraryUpdateError_... */
  class Failure(val code: String, cause: Throwable? = null) : Exception(code, cause)

  /** One thing at a time: a check, a download or an installation */
  val worker = Executors.newSingleThreadExecutor()

  @Volatile var visible = false
  @Volatile var error: String? = null
  @Volatile var progress = -1
  /** The page on the screen, if there is one */
  @Volatile var changed: (() -> Unit)? = null
  /** Asks the player; only on the main thread */
  @Volatile var playing: (() -> Boolean)? = null

  fun store(context: Context): SharedPreferences =
    context.getSharedPreferences("free_library_update", Context.MODE_PRIVATE)

  fun auto(context: Context) = store(context).getBoolean("auto", true)

  /** Android 12 and newer let an app update itself without a question */
  val quiet get() = Build.VERSION.SDK_INT >= Build.VERSION_CODES.S

  fun allowed(context: Context) =
    Build.VERSION.SDK_INT < Build.VERSION_CODES.O || context.packageManager.canRequestPackageInstalls()

  fun version(context: Context): String =
    context.packageManager.getPackageInfo(context.packageName, 0).versionName ?: "0.0.0"

  private fun number(version: String): Int {
    val parts = version.split(".").map { it.toIntOrNull() ?: 0 }
    return parts.getOrElse(0) { 0 } * 10000 + parts.getOrElse(1) { 0 } * 100 + parts.getOrElse(2) { 0 }
  }

  /** The version that waits, or null */
  fun latest(context: Context): String? =
    store(context).getString("latest", null)?.takeIf { number(it) > number(version(context)) }

  fun status(context: Context): JSObject {
    val store = store(context)
    val latest = latest(context)
    return JSObject().apply {
      put("version", version(context))
      put("latest", latest ?: JSONObject.NULL)
      put("notes", if (latest == null) "" else store.getString("notes", ""))
      put("news", if (store.getString("installed", null) == version(context)) store.getString("news", "") else "")
      put("checked", store.getLong("checked", 0))
      put("auto", auto(context))
      put("quiet", quiet)
      put("allowed", allowed(context))
      put("error", error ?: JSONObject.NULL)
      put("progress", progress)
    }
  }

  // ---------- GitHub ----------

  private fun open(address: String): HttpURLConnection =
    (URL(address).openConnection() as HttpURLConnection).apply {
      connectTimeout = 20_000
      readTimeout = 30_000
      setRequestProperty("User-Agent", "Free-Library-for-Audiobookshelf")
    }

  private fun text(address: String): String {
    val connection = open(address)
    try {
      return connection.inputStream.bufferedReader().use { it.readText() }
    } finally {
      connection.disconnect()
    }
  }

  /** Asks GitHub for the newest version of the app; the releases of the module are not looked at. */
  fun check(context: Context) {
    val api = context.getString(R.string.free_library_repository)
    try {
      val tags = JSONArray(text("$api/git/matching-refs/tags/app-v"))
      val newest = (0 until tags.length())
        .mapNotNull { Regex("^refs/tags/app-v(\\d+\\.\\d+\\.\\d+)$").find(tags.getJSONObject(it).getString("ref"))?.groupValues?.get(1) }
        .maxByOrNull { number(it) }
      val edit = store(context).edit()
      if (newest == null || number(newest) <= number(version(context))) {
        edit.remove("latest")
        file(context).delete()
      } else {
        val release = try {
          JSONObject(text("$api/releases/tags/app-v$newest"))
        } catch (absent: FileNotFoundException) {
          null // the tag is there, the release is being published right now
        }
        val assets = release?.getJSONArray("assets") ?: JSONArray()
        val apk = (0 until assets.length()).map { assets.getJSONObject(it) }.firstOrNull { it.getString("name").endsWith(".apk") }
        val sum = apk?.optString("digest")?.takeIf { it.startsWith("sha256:") }?.removePrefix("sha256:")
        if (release != null && apk != null && sum != null) {
          edit.putString("latest", newest)
          edit.putString("url", apk.getString("browser_download_url"))
          edit.putString("sum", sum)
          edit.putLong("size", apk.getLong("size"))
          edit.putString("notes", release.optString("body"))
        }
      }
      edit.putLong("checked", System.currentTimeMillis()).apply()
    } catch (problem: Exception) { // no network, or an answer that is not GitHub's
      throw Failure("offline", problem)
    }
  }

  // ---------- the file ----------

  private fun file(context: Context) = File(context.cacheDir, "free-library-update.apk")

  private fun sum(file: File): String {
    val digest = MessageDigest.getInstance("SHA-256")
    file.inputStream().use { input ->
      val buffer = ByteArray(1 shl 16)
      while (true) {
        val read = input.read(buffer)
        if (read < 0) break
        digest.update(buffer, 0, read)
      }
    }
    return digest.digest().joinToString("") { "%02x".format(it) }
  }

  private fun download(context: Context): File {
    val store = store(context)
    val expected = store.getString("sum", "")
    val size = store.getLong("size", 0)
    val file = file(context)
    if (file.exists() && sum(file) == expected) return file
    file.delete()
    if (context.cacheDir.usableSpace < size * 4) throw Failure("space") // the file, its copy at Android and the app
    try {
      val connection = open(store.getString("url", "")!!)
      try {
        connection.inputStream.use { input ->
          file.outputStream().use { output ->
            val buffer = ByteArray(1 shl 16)
            var done = 0L
            while (true) {
              val read = input.read(buffer)
              if (read < 0) break
              output.write(buffer, 0, read)
              done += read
              tell(if (size > 0) (done * 100 / size).toInt().coerceAtMost(99) else 0)
            }
          }
        }
      } finally {
        connection.disconnect()
      }
    } catch (problem: IOException) {
      file.delete()
      throw Failure("offline", problem)
    }
    if (sum(file) != expected) {
      file.delete()
      throw Failure("file")
    }
    return file
  }

  private fun tell(percent: Int) {
    if (percent == progress) return
    progress = percent
    changed?.invoke()
  }

  // ---------- installing ----------

  /** Downloads if needed and gives the file to Android. The answer comes to FreeLibraryUpdateReceiver. */
  fun install(context: Context) {
    try {
      val file = download(context)
      tell(100)
      val installer = context.packageManager.packageInstaller
      installer.mySessions.forEach { runCatching { installer.abandonSession(it.sessionId) } }
      val params = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL)
      params.setAppPackageName(context.packageName)
      params.setSize(file.length())
      if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
        params.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED)
      }
      val id = installer.createSession(params)
      installer.openSession(id).use { session ->
        session.openWrite("app", 0, file.length()).use { output ->
          file.inputStream().use { it.copyTo(output) }
          session.fsync(output)
        }
        val answer = Intent(context, FreeLibraryUpdateReceiver::class.java)
        // Android writes its answer into this intent, so it has to be changeable
        val flags = PendingIntent.FLAG_UPDATE_CURRENT or (if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) PendingIntent.FLAG_MUTABLE else 0)
        session.commit(PendingIntent.getBroadcast(context, id, answer, flags).intentSender)
      }
    } catch (problem: Failure) {
      throw problem
    } catch (problem: Exception) {
      throw Failure("install", problem)
    } finally {
      progress = -1
    }
  }

  /** Does the update disturb nobody now: no page on the screen, no sound, no downloads? Main thread only. */
  @Suppress("DEPRECATION") // still answers for the services of the app itself
  fun idle(context: Context): Boolean {
    val audio = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
    val activities = context.getSystemService(Context.ACTIVITY_SERVICE) as ActivityManager
    val downloads = activities.getRunningServices(50).any { it.service.className == DownloadService::class.java.name }
    val sound = audio.isMusicActive || runCatching { playing?.invoke() }.getOrNull() == true
    return !visible && !sound && !downloads
  }

  // ---------- by itself, a few times a day ----------

  fun schedule(context: Context) {
    val jobs = context.getSystemService(Context.JOB_SCHEDULER_SERVICE) as JobScheduler
    if (!auto(context)) {
      jobs.cancel(JOB_CHECK)
      jobs.cancel(JOB_LATER)
      return
    }
    if (jobs.allPendingJobs.any { it.id == JOB_CHECK }) return
    jobs.schedule(
      JobInfo.Builder(JOB_CHECK, ComponentName(context, FreeLibraryUpdateJob::class.java))
        .setPeriodic(TimeUnit.HOURS.toMillis(6))
        .setRequiredNetworkType(JobInfo.NETWORK_TYPE_UNMETERED)
        .setPersisted(true)
        .build()
    )
  }

  private fun later(context: Context) {
    val jobs = context.getSystemService(Context.JOB_SCHEDULER_SERVICE) as JobScheduler
    jobs.schedule(
      JobInfo.Builder(JOB_LATER, ComponentName(context, FreeLibraryUpdateJob::class.java))
        .setMinimumLatency(TimeUnit.MINUTES.toMillis(30))
        .setRequiredNetworkType(JobInfo.NETWORK_TYPE_UNMETERED)
        .setPersisted(true)
        .build()
    )
  }

  /** The whole job; on the worker, `done` is called at the end if the app is still there. */
  fun work(context: Context, look: Boolean, done: () -> Unit) {
    worker.execute {
      try {
        if (look) check(context)
        changed?.invoke()
        val latest = latest(context)
        if (latest != null && auto(context)) {
          if (quiet && allowed(context)) {
            download(context)
            progress = -1
            Handler(Looper.getMainLooper()).post {
              val free = idle(context)
              worker.execute {
                try {
                  if (free) {
                    store(context).edit().putBoolean("silent", true).apply()
                    install(context)
                  } else later(context)
                } catch (problem: Exception) {
                  Log.w(TAG, "Not installed", problem)
                } finally {
                  done()
                }
              }
            }
            return@execute
          }
          announce(context, latest)
        }
      } catch (problem: Exception) { // next time
        Log.w(TAG, "Not updated", problem)
      }
      progress = -1
      done()
    }
  }

  /** Where Android wants a tap, or permission: one notification for each version. It opens the window in the app. */
  fun announce(context: Context, latest: String) {
    val store = store(context)
    if (visible || store.getString("told", null) == latest) return
    store.edit().putString("told", latest).apply()
    if (russian) notify(context, "update", "Вышла версия $latest", "Нажмите, чтобы посмотреть, что нового, и установить", "Установить")
    else notify(context, "update", "Version $latest is out", "Tap to see what is new and to install it", "Install")
  }

  private val russian get() = Locale.getDefault().language == "ru"

  private fun notify(context: Context, what: String, title: String, text: String, button: String?) {
    val manager = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
      // of the usual importance, or Android hides it among the silent ones; but without a sound
      val channel = NotificationChannel(CHANNEL, if (russian) "Обновление приложения" else "Updates of the app", NotificationManager.IMPORTANCE_DEFAULT)
      channel.setSound(null, null)
      channel.enableVibration(false)
      manager.createNotificationChannel(channel)
    }
    val open = Intent(context, MainActivity::class.java).putExtra(OPEN, what).putExtra(MADE, System.currentTimeMillis()).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    val tap = PendingIntent.getActivity(context, NOTIFICATION, open, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
    val builder = NotificationCompat.Builder(context, CHANNEL)
      .setSmallIcon(R.drawable.fl_notification)
      .setContentTitle(title)
      .setContentText(text)
      .setContentIntent(tap)
      .setAutoCancel(true)
    if (button != null) builder.addAction(0, button, tap)
    manager.notify(NOTIFICATION, builder.build())
  }

  /** The new version has started: the file is not needed any more. If nobody has asked for it, say that it is here. */
  fun updated(context: Context) {
    file(context).delete()
    (context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager).cancel(NOTIFICATION)
    val store = store(context)
    val version = version(context)
    val edit = store.edit()
    if (store.getString("latest", null) == version) edit.putString("installed", version).putString("news", store.getString("notes", ""))
    val silent = store.getBoolean("silent", false)
    edit.remove("latest").remove("notes").remove("told").remove("silent").apply()
    if (silent) {
      if (russian) notify(context, "settings", "Обновлено до версии $version", "Нажмите, чтобы узнать, что нового", null)
      else notify(context, "settings", "Updated to version $version", "Tap to see what is new", null)
    }
    schedule(context)
  }
}

/** The answers of Android: the question to the person, a failure, or "the new version is in place". */
class FreeLibraryUpdateReceiver : BroadcastReceiver() {
  override fun onReceive(context: Context, intent: Intent) {
    if (intent.action == Intent.ACTION_MY_PACKAGE_REPLACED) return FreeLibraryUpdates.updated(context)
    when (val answer = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)) {
      PackageInstaller.STATUS_PENDING_USER_ACTION -> {
        @Suppress("DEPRECATION") val question = intent.getParcelableExtra<Intent>(Intent.EXTRA_INTENT)
        if (FreeLibraryUpdates.visible && question != null) context.startActivity(question.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        else FreeLibraryUpdates.latest(context)?.let { FreeLibraryUpdates.announce(context, it) }
      }
      PackageInstaller.STATUS_SUCCESS -> Unit
      PackageInstaller.STATUS_FAILURE_ABORTED -> Unit // the person said no
      else -> {
        Log.w("FreeLibraryUpdates", "Android refused: $answer ${intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE)}")
        FreeLibraryUpdates.error = if (answer == PackageInstaller.STATUS_FAILURE_STORAGE) "space" else "install"
      }
    }
    FreeLibraryUpdates.changed?.invoke()
  }
}

class FreeLibraryUpdateJob : JobService() {
  override fun onStartJob(params: JobParameters): Boolean {
    FreeLibraryUpdates.work(applicationContext, params.jobId == FreeLibraryUpdates.JOB_CHECK) { jobFinished(params, false) }
    return true
  }

  override fun onStopJob(params: JobParameters) = false // no Wi-Fi any more: next time
}

@CapacitorPlugin(name = "FreeLibraryUpdater")
class FreeLibraryUpdater : Plugin() {
  private var open: String? = null

  override fun load() {
    FreeLibraryUpdates.changed = { notifyListeners("update", FreeLibraryUpdates.status(context)) }
    FreeLibraryUpdates.playing = {
      val main = activity as MainActivity
      main.isPlayerNotificationServiceInitialized() && main.foregroundService.currentPlayer.isPlaying
    }
    look(activity.intent)
    FreeLibraryUpdates.schedule(context)
    FreeLibraryWishes.keep(context)
  }

  /** Was the app opened from the notification about a new version? */
  private fun look(intent: Intent?) {
    val what = intent?.getStringExtra(FreeLibraryUpdates.OPEN) ?: return
    intent.removeExtra(FreeLibraryUpdates.OPEN)
    // Android brings the same intent again when the app comes back from the list of recent ones: it works once
    val made = intent.getLongExtra(FreeLibraryUpdates.MADE, 0)
    val store = FreeLibraryUpdates.store(context)
    if (made != 0L && store.getLong("opened", 0) == made) return
    if (made != 0L) store.edit().putLong("opened", made).apply()
    if (what.startsWith("wish:")) FreeLibraryWishes.opened(context)
    if (hasListeners("open")) notifyListeners("open", JSObject().put("what", what)) else open = what
  }

  override fun handleOnNewIntent(intent: Intent) = look(intent)

  override fun handleOnStart() {
    FreeLibraryUpdates.visible = true
    // the job waits for Wi-Fi and for its hour; whenever the app is opened, it looks at once
    val age = System.currentTimeMillis() - FreeLibraryUpdates.store(context).getLong("checked", 0)
    if (FreeLibraryUpdates.auto(context) && age > TimeUnit.HOURS.toMillis(1)) {
      FreeLibraryUpdates.worker.execute {
        runCatching { FreeLibraryUpdates.check(context) }
        FreeLibraryUpdates.changed?.invoke()
      }
    }
  }

  override fun handleOnStop() {
    FreeLibraryUpdates.visible = false
  }

  override fun handleOnDestroy() {
    FreeLibraryUpdates.visible = false
    FreeLibraryUpdates.changed = null
    FreeLibraryUpdates.playing = null
  }

  /** Runs one thing on the worker and answers with the new state; a failure is a part of the state. */
  private fun run(call: PluginCall, work: () -> Unit) {
    FreeLibraryUpdates.worker.execute {
      FreeLibraryUpdates.error = null
      try {
        work()
      } catch (problem: FreeLibraryUpdates.Failure) {
        Log.w("FreeLibraryUpdates", "Failed", problem)
        FreeLibraryUpdates.error = problem.code
      }
      call.resolve(FreeLibraryUpdates.status(context))
    }
  }

  @PluginMethod
  fun status(call: PluginCall) {
    call.resolve(FreeLibraryUpdates.status(context).put("open", open ?: JSONObject.NULL))
    open = null
  }

  @PluginMethod
  fun check(call: PluginCall) = run(call) { FreeLibraryUpdates.check(context) }

  @PluginMethod
  fun install(call: PluginCall) = run(call) {
    FreeLibraryUpdates.store(context).edit().remove("silent").apply()
    FreeLibraryUpdates.install(context)
  }

  @PluginMethod
  fun setAuto(call: PluginCall) {
    FreeLibraryUpdates.store(context).edit().putBoolean("auto", call.getBoolean("on", true) == true).apply()
    FreeLibraryUpdates.schedule(context)
    call.resolve(FreeLibraryUpdates.status(context))
  }

  /** Where the morning news of the list "Want to listen" are; an empty key: nowhere any more */
  @PluginMethod
  fun watchWishes(call: PluginCall) {
    FreeLibraryWishes.watch(context, call.getString("url").orEmpty(), call.getString("key").orEmpty())
    call.resolve()
  }

  /** Android's own page "Install unknown apps" for this app */
  @PluginMethod
  fun allow(call: PluginCall) {
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
      activity.startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${context.packageName}")))
    }
    call.resolve()
  }
}
