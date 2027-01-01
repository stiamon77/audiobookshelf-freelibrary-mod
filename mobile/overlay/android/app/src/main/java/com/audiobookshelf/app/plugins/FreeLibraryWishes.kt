package com.audiobookshelf.app.plugins

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.app.job.JobService
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.os.Build
import android.util.Log
import androidx.core.app.NotificationCompat
import com.audiobookshelf.app.MainActivity
import com.audiobookshelf.app.R
import java.net.HttpURLConnection
import java.net.URL
import java.util.Calendar
import java.util.Locale
import java.util.concurrent.TimeUnit
import org.json.JSONArray
import org.json.JSONObject

/**
 * In the morning: which books of the list "Want to listen" came to the server at night. The module
 * is asked with a key that opens only this, so the session of the listener is not touched.
 */
object FreeLibraryWishes {
  private const val TAG = "FreeLibraryWishes"
  private const val CHANNEL = "free_library_wishes"
  private const val NOTIFICATION = 7311
  const val JOB_MORNING = 7312
  private const val HOUR = 9
  /** After this hour it is not tried again until the next morning */
  private const val EVENING = 21

  private fun store(context: Context) = context.getSharedPreferences("free_library_wishes", Context.MODE_PRIVATE)

  /** Where to ask; an empty key: the listener has signed out */
  fun watch(context: Context, url: String, key: String) {
    val store = store(context)
    if (key.isEmpty()) {
      store.edit().clear().apply()
      (context.getSystemService(Context.JOB_SCHEDULER_SERVICE) as JobScheduler).cancel(JOB_MORNING)
      return
    }
    store.edit().putString("url", url).putString("key", key).apply()
    keep(context)
  }

  /** The morning job stands, if there is anybody to ask */
  fun keep(context: Context) {
    val jobs = context.getSystemService(Context.JOB_SCHEDULER_SERVICE) as JobScheduler
    if (store(context).contains("key") && jobs.allPendingJobs.none { it.id == JOB_MORNING }) schedule(context, untilMorning())
  }

  private fun untilMorning(): Long {
    val now = Calendar.getInstance()
    val next = (now.clone() as Calendar).apply {
      set(Calendar.HOUR_OF_DAY, HOUR)
      set(Calendar.MINUTE, 0)
      set(Calendar.SECOND, 0)
      if (!after(now)) add(Calendar.DAY_OF_YEAR, 1)
    }
    return next.timeInMillis - now.timeInMillis
  }

  private fun schedule(context: Context, wait: Long) {
    (context.getSystemService(Context.JOB_SCHEDULER_SERVICE) as JobScheduler).schedule(
      JobInfo.Builder(JOB_MORNING, ComponentName(context, FreeLibraryWishJob::class.java))
        .setMinimumLatency(wait)
        .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
        .setPersisted(true)
        .build()
    )
  }

  private fun ask(context: Context, told: JSONArray): JSONObject? {
    val store = store(context)
    val connection = URL(store.getString("url", "")).openConnection() as HttpURLConnection
    try {
      connection.requestMethod = "POST"
      connection.connectTimeout = 20_000
      connection.readTimeout = 30_000
      connection.doOutput = true
      connection.setRequestProperty("Content-Type", "application/json")
      connection.setRequestProperty("Authorization", "Bearer ${store.getString("key", "")}")
      connection.outputStream.use { it.write(JSONObject().put("told", told).toString().toByteArray()) }
      if (connection.responseCode != 200) return null // another module, or another key: the app brings the right one
      return JSONObject(connection.inputStream.bufferedReader().use { it.readText() }).optJSONObject("data")
    } finally {
      connection.disconnect()
    }
  }

  private fun daytime() = Calendar.getInstance().get(Calendar.HOUR_OF_DAY) in HOUR until EVENING

  /** The whole job. On the worker of the updates: one thing at a time. */
  fun work(context: Context, done: () -> Unit) {
    FreeLibraryUpdates.worker.execute {
      var wait = untilMorning()
      try {
        val news = ask(context, JSONArray())
        val books = news?.optJSONArray("books") ?: JSONArray()
        val manager = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        if (books.length() > 0 && (Build.VERSION.SDK_INT < Build.VERSION_CODES.N || manager.areNotificationsEnabled())) {
          tell(context, books, news?.optString("playlist").orEmpty())
          ask(context, JSONArray((0 until books.length()).map { books.getJSONObject(it).getString("id") }))
        }
        if ((news?.optInt("coming") ?: 0) > 0 && daytime()) wait = TimeUnit.HOURS.toMillis(1) // a big book is still on its way
      } catch (problem: Exception) { // the server is out of reach now: away from home, or asleep
        Log.w(TAG, "No news", problem)
        if (daytime()) wait = TimeUnit.HOURS.toMillis(1)
      }
      if (store(context).contains("key")) schedule(context, wait)
      done()
    }
  }

  private fun books(count: Int) = when {
    count % 10 == 1 && count % 100 != 11 -> "$count книга"
    count % 10 in 2..4 && count % 100 !in 12..14 -> "$count книги"
    else -> "$count книг"
  }

  private fun tell(context: Context, books: JSONArray, playlist: String) {
    val russian = Locale.getDefault().language == "ru"
    val manager = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
      manager.createNotificationChannel(
        NotificationChannel(CHANNEL, if (russian) "Книги из «Хочу послушать»" else "Books from “Want to listen”", NotificationManager.IMPORTANCE_DEFAULT)
      )
    }
    val first = books.getJSONObject(0)
    val one = books.length() == 1
    val title = if (one) { if (russian) "Загружена «${first.getString("title")}»" else "“${first.getString("title")}” is here" }
      else if (russian) "За ночь: ${books(books.length())}" else "${books.length()} books came at night"
    val text = if (one) first.optString("author") else (0 until books.length()).joinToString(", ") { books.getJSONObject(it).getString("title") }
    val builder = NotificationCompat.Builder(context, CHANNEL)
      .setSmallIcon(R.drawable.fl_notification)
      .setContentTitle(title)
      .setContentText(text)
      .setStyle(NotificationCompat.BigTextStyle().bigText(text))
      .setContentIntent(open(context, 1, if (one) "wish:item:${first.getString("id")}" else "wish:playlist:$playlist"))
      .setAutoCancel(true)
    if (one) builder.addAction(0, if (russian) "Слушать" else "Listen", open(context, 2, "wish:play:${first.getString("id")}"))
    else builder.addAction(0, if (russian) "Открыть список" else "Open the list", open(context, 2, "wish:playlist:$playlist"))
    manager.notify(NOTIFICATION, builder.build())
  }

  private fun open(context: Context, number: Int, what: String): PendingIntent {
    val intent = Intent(context, MainActivity::class.java).putExtra(FreeLibraryUpdates.OPEN, what).putExtra(FreeLibraryUpdates.MADE, System.currentTimeMillis()).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    return PendingIntent.getActivity(context, NOTIFICATION + number, intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
  }

  /** A button of a notification does not take it away by itself */
  fun opened(context: Context) = (context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager).cancel(NOTIFICATION)
}

class FreeLibraryWishJob : JobService() {
  override fun onStartJob(params: JobParameters): Boolean {
    FreeLibraryWishes.work(applicationContext) { jobFinished(params, false) }
    return true
  }

  override fun onStopJob(params: JobParameters) = true // the network is gone: when it is back
}
