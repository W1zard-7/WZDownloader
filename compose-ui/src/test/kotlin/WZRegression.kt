@file:OptIn(androidx.compose.ui.ExperimentalComposeUiApi::class)
import androidx.compose.ui.ImageComposeScene
import androidx.compose.ui.unit.*
import androidx.compose.foundation.layout.*
import androidx.compose.material3.Surface
import androidx.compose.ui.Modifier
import com.w1zard.wzdownloader.viewmodel.*
import com.w1zard.wzdownloader.api.*
import com.w1zard.wzdownloader.ui.screens.*
import com.w1zard.wzdownloader.theme.WZExpressiveTheme
import java.io.File
import kotlinx.coroutines.*

private fun ui(width:Int,page:String){
    val vm=AppViewModel()
    val history=HistoryItem("fixture",title="比赛复盘 · 第二集",label="1080P",size=1024*1024*110,path="sample.mp4",exists=true,finished_at=1_797_791_200.0)
    vm.history.addAll((1..30).map{history.copy(id=it.toString())})
    vm.tasks.addAll((1..8).map{TaskItem(id=it.toString(),title="素材练习 · 第 $it 集",label="1080P",status=if(it>3)"paused" else "downloading",total=48_000_000,downloaded=16_000_000,progress=33.3)})
    if (page=="tasks" || page=="new") {
        vm.tasks[7]=vm.tasks[7].copy(status="error", error="找不到对应的分集，请重新确认链接。", error_stage="解析", progress=0.0, total=0)
        vm.tasks[6]=vm.tasks[6].copy(status="processing", phase="正在合并音视频")
    }
    vm.history[0]=vm.history[0].copy(can_supplement=true, subtitle_warning="字幕服务限流，本次已跳过字幕")
    vm.settings=vm.settings.copy(save_dir="D:\\Downloads")
    val scene=ImageComposeScene(width,442,Density(1f),LayoutDirection.Ltr,Dispatchers.Unconfined){
        WZExpressiveTheme("dark","indigo"){
            Surface(Modifier.fillMaxSize()){
                when(page){
                    "history" -> HistoryScreen(vm)
                    "tasks" -> TasksScreen(vm)
                    "about" -> AboutScreen(vm)
                    "folders" -> Column(Modifier.fillMaxWidth().padding(24.dp),verticalArrangement=Arrangement.spacedBy(12.dp)) {
                        DownloadDestination(vm, null, 0, null, Modifier.fillMaxWidth(), "v:2160")
                        SpaceLine(DiskReport(ok=true, free=17920000800, required=1240010000, unknown=false))
                        SpaceLine(DiskReport(ok=true, free=3200000, required=1240010000, unknown=false, insufficient=true))
                        SpaceLine(DiskReport(ok=true, free=17920000800, unknown=true), batch=true)
                    }
                    "settings" -> SettingsScreen(vm,null)
                    else -> NewDownloadScreen(vm,null)
                }
            }
        }
    }
    try {
        scene.render(0);scene.render(150000000L)
        File("../build/verify/$page-$width.png").writeBytes(scene.render(800000000L).encodeToData()!!.bytes)
    }finally{scene.close();vm.scope.cancel()}
}
fun main(){
    val sim=ProcessBuilder(File("../.venv/Scripts/python.exe").absolutePath,"-u","../tests/desktop_service.py")
        .redirectError(ProcessBuilder.Redirect.INHERIT).start()
    val input=sim.inputStream.bufferedReader()
    val output=sim.outputStream.bufferedWriter()
    fun event(s:String):String{output.write(s);output.newLine();output.flush();return input.readLine()}
    try{
        val addr=checkNotNull(input.readLine())
        check(addr.startsWith("http://127.0.0.1:"))
        System.setProperty("wz.testPort",addr.substringAfterLast(':'))
        check(CoreClient.BASE_URL==addr)
        runBlocking(Dispatchers.Main){
            suspend fun until(done:()->Boolean){withTimeout(8000){while(!done())delay(25)}}
            event("old")
            check(!CoreClient.ping() && CoreClient.startupError != null)
            check(!CoreClient.ensureBackendRunning())
            println("QA old version correctly rejected")
            event("current")
            check(CoreClient.ping())
            val vm=AppViewModel()
            val mixed = ParsedMedia(options=listOf(
                MediaOption(value="img:all",kind="image"),
                MediaOption(value="img:1",kind="image",thumbnail="photo1"),
                MediaOption(value="img:2",kind="image",thumbnail="photo2"),
                MediaOption(value="v:1080_p3",thumbnail="video3")))
            vm.selectedQuality="v:1080_p3"
            check(vm.previewSlides(mixed).single().thumbnail=="video3")
            vm.selectedQuality="img:all"
            check(vm.previewSlides(mixed).map { it.thumbnail }==listOf("photo1","photo2"))
            val carousel=mixed.copy(options=mixed.options.dropLast(1)+MediaOption(value="v:p3",thumbnail="ig3"))
            check(vm.previewSlides(carousel).size==3)
            vm.selectedQuality=""
            println("QA mixed video and photo selection uses matching thumbnail and album count")
            vm.settings=checkNotNull(CoreClient.fetchSettings())
            event("events")
            vm.refreshNow()
            val next=CoreClient.fetchState()
            println("QA next after refresh: URL="+next.pending_parse_url+" toast="+next.toasts.size+" notification="+next.notifications.size+" requests="+event("calls"))
            check(next.parse_urls.single().endsWith("/sent") && next.toasts.size==1 && next.notifications.size==1)
            check(CoreClient.fetchState(next.event_id).parse_urls.isEmpty())
            vm.redownload("https://x.com/test/status/slow")
            delay(100)
            vm.redownload("https://x.com/test/status/fast")
            until{ !vm.isParsing }
            println("QA quick redownload UI input="+vm.urlInput.substringAfterLast('/')+" media="+vm.parsedMedia?.title+" calls="+event("calls"))
            check(vm.parsedMedia?.url?.endsWith("/fast")==true && event("calls")=="slow,fast")
            val link="https://www.youtube.com/watch?v=22222222222&list=PL123"
            vm.editUrl(link)
            vm.submitUrl()
            until{vm.parsedMedia!=null}
            vm.selectedQuality="v:720"
            println("QA single preview destination="+File(vm.destination!!).name+" choice="+vm.selectedQuality)
            vm.openPlaylist()
            until{vm.selection!=null}
            vm.confirmSelection(setOf(2), playlistPreset(vm.selectedQuality))
            until{vm.selection==null}
            delay(300)
            println("QA selected playlist item actual: "+event("tasks"))
            check(event("tasks")=="custom v:720")
            check(playlistPreset("a:m4a")=="a:m4a" && playlistPreset("v:2160")=="2160")
            vm.editUrl("https://www.bilibili.com/video/BVsingle")
            // Use a test URL without an external list request.
            vm.editUrl("https://x.com/test/status/current")
            vm.submitUrl()
            until{vm.parsedMedia!=null}
            vm.startSelectedParsedDownload()
            vm.startSelectedParsedDownload()
            until{vm.parsedMedia==null}
            delay(300)
            println("QA two immediate submits actual: "+event("tasks"))
            check(event("tasks").split(",").size==2)
            vm.redownload("https://x.com/test/status/current")
            until { vm.parsedMedia != null && !vm.isParsing }
            vm.startSelectedParsedDownload()
            until { vm.duplicate != null }
            check(event("tasks").split(",").size==2)
            vm.resolveDuplicate("copy")
            until { vm.parsedMedia==null && !vm.addingTask }
            check(event("tasks").split(",").size==3)
            val custom = checkNotNull(vm.destination)
            val classified = vm.settings.copy(auto_classify=true, use_last_dir=false)
            check(defaultDownloadFolder(classified,"v:720")==File(classified.save_dir,"视频").path)
            check(defaultDownloadFolder(classified,"a:mp3")==File(classified.save_dir,"音频").path)
            check(defaultDownloadFolder(classified,"img:all")==File(classified.save_dir,"图片").path)
            check(defaultDownloadFolder(classified,"bt")==classified.save_dir)
            check(defaultDownloadFolder(classified.copy(auto_classify=false),"v:720")==classified.save_dir)
            vm.toggleFavorite(custom)
            until { vm.saving==0 }
            check(CoreClient.fetchSettings()?.favorite_dirs == listOf(custom))
            vm.chooseDestination(false)
            until { vm.saving==0 }
            check(vm.destination==null)
            vm.chooseDestination(true,custom)
            until { vm.saving==0 }
            check(vm.destination==custom)
            val capacity=CoreClient.diskReport(custom,1024L,"v:2160",true,false)
            check(capacity.ok && capacity.free>0 && capacity.required==3072L)
            val missing=CoreClient.diskReport(File(custom,"absent").absolutePath,1024L,"v:720",false,false)
            check(!missing.ok)
            val runtimeSettings=checkNotNull(CoreClient.fetchSettings())
            check(runtimeSettings.prefer_node)
            check(CoreClient.saveSettings(runtimeSettings.copy(prefer_node=false))?.prefer_node == false)
            check(CoreClient.fetchSettings()?.prefer_node == false)
            check(CoreClient.saveSettings(runtimeSettings)?.prefer_node == true)
            val check=CoreClient.diagnostics()
            check(check.ok && check.checks.any { it.title=="QuickJS-NG" && it.state=="ok" })
            val summary=diagnosticText(check.copy(checks=check.checks+listOf(
                ComponentCheck("cookie","secret","ok"),ComponentCheck("Node.js","https://example.invalid/?token=a","ok"))))
            check(!summary.contains("secret") && !summary.contains("http") && !summary.contains(custom))
            println("QA duplicate detection and force copy, folders, free space and private diagnostics OK")
            vm.scope.cancel()
            check(CoreClient.ping())
            event("clearevents")
            val vm2=AppViewModel()
            vm2.start()
            until{vm2.backendReady && vm2.tasks.isNotEmpty()}
            vm2.redownload("https://x.com/test/status/slow")
            until{event("calls")=="slow"}
            event("pending")
            until{event("eventstate")=="consumed"}
            println("QA plugin during slow: isParsing="+vm2.isParsing+" calls="+event("calls"))
            until{vm2.parsedMedia!=null && !vm2.isParsing}
            vm2.startSelectedParsedDownload()
            until{vm2.parsedMedia?.url?.endsWith("/extension-after-slow")==true}
            val field=vm2.javaClass.getDeclaredField("torrentQueue")
            field.isAccessible=true
            val waiting=(field.get(vm2) as Collection<*>).size
            println("QA after single confirmed, pending queue="+waiting+" input="+vm2.urlInput+" calls="+event("calls"))
            check(waiting==0 && event("calls")=="slow,extension-after-slow")
            vm2.checkRelease()
            vm2.checkYtdlpCore()
            until { !vm2.checkingRelease && vm2.ytdlpAction.isEmpty() }
            check(vm2.release?.version=="3.3.0" && vm2.showYtdlpUpdate && vm2.ytdlpCheck?.version=="2026.12.25")
            println("QA both update responses ready for one prompt")
            vm2.requestComponents()
            until { vm2.componentUpdate.state == "ready" }
            check(vm2.componentUpdate.total == 4567L && vm2.componentUpdate.components == listOf("桌面程序"))
            vm2.requestComponents(install = true)
            until { vm2.componentUpdate.state == "done" }
            check(vm2.componentUpdate.path.endsWith("WZDownloader.exe"))
            println("QA incremental preview, explicit confirmation and completion OK")
            vm2.manageTool("local")
            until { vm2.toolReport?.msg == "local" }
            check(vm2.toolReport!!.tools.single().version == "")
            vm2.manageTool("check")
            until { vm2.toolReport?.msg == "check" }
            check(vm2.toolReport!!.tools.single().version == "1.38.0")
            vm2.toolReport = null
            println("QA optional tool update status and version check OK")
            event("pause")
            vm2.refreshNow()
            vm2.redownload(link)
            until { !vm2.isParsing && vm2.parsedMedia?.playlist_url == link }
            vm2.selectedQuality="v:720"
            vm2.openPlaylist()
            until { vm2.selection != null }
            val beforeReload = vm2.selection!!.token
            vm2.finishSelection()
            vm2.reloadDaemonCore()
            until { vm2.ytdlpAction.isEmpty() }
            check(vm2.parsedMedia?.playlist_url == link && vm2.playlist == null && vm2.selectedQuality == "v:720")
            vm2.openPlaylist()
            until { vm2.selection != null }
            check(vm2.selection!!.token != beforeReload)
            println("QA reload re-read preview and issued new playlist token, quality preserved")
            vm2.scope.cancel()
            for(page in listOf("history","tasks","settings","new","folders","about"))ui(564,page)
            ui(696,"history")
            ui(805,"history")
            println("QA renders saved")
        }
    } finally {
        output.close()
        sim.waitFor(4,java.util.concurrent.TimeUnit.SECONDS)
    }
}
