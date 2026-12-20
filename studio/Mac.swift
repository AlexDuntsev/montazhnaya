import Cocoa
import WebKit
import UniformTypeIdentifiers
final class Studio: NSObject, NSApplicationDelegate, WKScriptMessageHandler, WKNavigationDelegate, NSWindowDelegate, WKUIDelegate {
    var window:NSWindow!
    var view:WKWebView!
    var engine:Process?
    let fm=FileManager.default
    let bundle=Bundle.main
    let appName="Монтажная"
    lazy var support=fm.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/Монтажная",isDirectory:true)
    lazy var assets=bundle.resourceURL!
    lazy var settings=support.appendingPathComponent("Питч.json")
    lazy var project:URL = {
        guard let d=try? Data(contentsOf:settings),let j=try? JSONSerialization.jsonObject(with:d) as? [String:String],let path=j["root"] else { return support.appendingPathComponent("Локальная библиотека") }
        return URL(fileURLWithPath:path)
    }()
    let base=URL(string:"http://127.0.0.1:48261")!
    var connected=false
    var shuttingDown=false
    func applicationDidFinishLaunching(_ notification:Notification){
        try? fm.createDirectory(at:support,withIntermediateDirectories:true)
        buildMenu()
        let config=WKWebViewConfiguration()
        config.mediaTypesRequiringUserActionForPlayback=[]
        config.preferences.isElementFullscreenEnabled=true
        config.userContentController.add(self,name:"mac")
        view=WKWebView(frame:.zero,configuration:config)
        view.navigationDelegate=self
        view.uiDelegate=self
        view.underPageBackgroundColor=NSColor(calibratedWhite:0.065,alpha:1)
        view.allowsBackForwardNavigationGestures=false
        let box=NSScreen.main?.visibleFrame ?? NSRect(x:0,y:0,width:1400,height:900)
        window=NSWindow(contentRect:NSMakeRect(0,0,min(box.width-45,1600),min(box.height-62,1000)),styleMask:[.titled,.resizable,.closable,.miniaturizable],backing:.buffered,defer:false)
        window.minSize=NSSize(width:930,height:625);window.title=appName
        window.appearance=NSAppearance(named:.darkAqua)
        window.titlebarAppearsTransparent=true;window.backgroundColor=NSColor(calibratedWhite:0.085,alpha:1)
        window.center();window.setFrameAutosaveName("StudioFrame")
        window.contentView=view;window.isReleasedWhenClosed=false;window.delegate=self
        window.makeKeyAndOrderFront(nil);NSApp.activate(ignoringOtherApps:true)
        view.loadHTMLString("<html style='background:#101113;color:#ddd;font:16px -apple-system'><body style='display:grid;place-items:center'><div style='text-align:center'><b style='font-size:28px;color:#dcfa6b'>Монтажная</b><p>Открываю видеопроекты…</p></div></body></html>",baseURL:nil)
        startEngine()
    }
    func startEngine(){
        let runtime=assets.appendingPathComponent("runtime")
        let studio=assets.appendingPathComponent("studio")
        let p=Process()
        p.executableURL=runtime.appendingPathComponent("bin/python3")
        p.arguments=["-B","-s",studio.appendingPathComponent("server.py").path]
        p.currentDirectoryURL=support
        var env=ProcessInfo.processInfo.environment
        for key in ["PYTHONPATH","PYTHONSTARTUP","PYTHONUSERBASE","PITCH_REVIEW_DATA","PITCH_PORT","PITCH_DESKTOP","PITCH_PROJECTS_DIR"] {env.removeValue(forKey:key)}
        env["PYTHONHOME"]=runtime.path;env["PITCH_HOME"]=project.path;env["PITCH_BIN"]=runtime.appendingPathComponent("bin").path
        env["PITCH_SUPPORT"]=support.path;env["PYTHONUTF8"]="1"
        env["PATH"]=runtime.appendingPathComponent("bin").path+":"+(env["PATH"] ?? "/usr/bin:/bin:/usr/sbin:/sbin")
        p.environment=env
        let logfile=support.appendingPathComponent("engine.log")
        if !fm.fileExists(atPath:logfile.path){fm.createFile(atPath:logfile.path,contents:nil)}
        if let log=try? FileHandle(forWritingTo:logfile){log.seekToEndOfFile();p.standardOutput=log;p.standardError=log}
        p.standardInput=FileHandle.nullDevice
        let media=support.appendingPathComponent("Видеомодули")
        let current=media.appendingPathComponent("av19.1.0-ff0.8.2")
        if !fm.isExecutableFile(atPath:runtime.appendingPathComponent("bin/ffmpeg").path){
            if !fm.fileExists(atPath:current.appendingPathComponent("ready").path){
                let a=NSAlert()
                a.messageText="Подготовить видео для просмотра?"
                a.informativeText="При первом запуске Монтажная загрузит PyAV и FFmpeg с PyPI (43 МБ) и проверит их контрольные суммы. Установка доступна только твоему пользователю. Исходники остаются на Mac."
                a.addButton(withTitle:"Загрузить компоненты")
                a.addButton(withTitle:"Выйти")
                guard a.runModal() == .alertFirstButtonReturn else{NSApp.terminate(self);return}
                view.loadHTMLString("""
                <html lang="ru" style="background:#101113;color:#eee;font:16px -apple-system">
                <body style="display:grid;place-items:center"><main style="text-align:center">
                <b style="color:#dcfa6b;font-size:26px">Готовлю Монтажную</b>
                <p>Загружаю и проверяю компоненты видео…</p>
                <progress style="width:290px;accent-color:#dcfa6b"></progress>
                <p style="color:#b4b6bd;font-size:14px">Это нужно только при первом запуске.</p>
                </main></body></html>
                """,baseURL:nil)
                p.arguments=["-B","-s",studio.appendingPathComponent("bootstrap.py").path,media.path]
                p.terminationHandler={ [weak self] task in
                    DispatchQueue.main.async {
                        guard let self=self,!self.shuttingDown else{return}
                        if task.terminationStatus==0 && self.fm.fileExists(atPath:current.appendingPathComponent("ready").path){
                            self.engine=nil
                            self.startEngine()
                        }else{
                            self.fail("Не удалось загрузить и проверить компоненты видео. Проверьте соединение и откройте приложение снова. Проекты не изменились.")
                        }
                    }
                }
                do{try p.run();engine=p}catch{fail(error.localizedDescription)}
                return
            }
            env["PYTHONPATH"]=current.appendingPathComponent("modules").path
            env["PITCH_BIN"]=current.appendingPathComponent("bin").path
            env["PATH"]=current.appendingPathComponent("bin").path+":"+(env["PATH"] ?? "/usr/bin:/bin")
            p.environment=env
        }
        do{try p.run();engine=p;waitForEngine(0)}catch{fail(error.localizedDescription)}
    }
    func waitForEngine(_ attempt:Int){
        var r=URLRequest(url:base.appendingPathComponent("health"));r.timeoutInterval=1
        URLSession.shared.dataTask(with:r){ [weak self] data,_,_ in
            DispatchQueue.main.async {
                guard let self=self,!self.shuttingDown else{return}
                if let d=data,let j=try? JSONSerialization.jsonObject(with:d)as? [String:Any],(j["app"] as? String)=="pitch-review",(j["revision"] as? Int)==3,self.engine?.isRunning==true{
                    self.connected=true
                    self.view.load(URLRequest(url:self.base))
                }else if attempt<80 && self.engine?.isRunning==true {
                    DispatchQueue.main.asyncAfter(deadline:.now()+0.12){self.waitForEngine(attempt+1)}
                }else {self.fail("Не удалось запустить локальную монтажную. Откройте журнал, чтобы увидеть причину.")}
            }
        }.resume()
    }
    func fail(_ message:String){
        let a=NSAlert();a.messageText="Не удалось открыть приложение";a.informativeText=message;a.addButton(withTitle:"Открыть журнал");a.addButton(withTitle:"Закрыть")
        if a.runModal() == .alertFirstButtonReturn {NSWorkspace.shared.open(support.appendingPathComponent("engine.log"))}
        NSApp.terminate(self)
    }
    func applicationShouldHandleReopen(_ sender:NSApplication,hasVisibleWindows flag:Bool)->Bool{window.makeKeyAndOrderFront(nil);return true}
    func applicationShouldTerminateAfterLastWindowClosed(_ sender:NSApplication)->Bool{return false}
    func windowWillClose(_ notification:Notification){js("document.querySelector('video')?.pause();if(typeof saveDraft=='function')saveDraft()")}
    func applicationWillTerminate(_ notification:Notification){shuttingDown=true;if engine?.isRunning==true{engine?.terminate()}}
    func js(_ script:String){view.evaluateJavaScript(script,completionHandler:nil)}
    func send(_ payload:[String:Any]){
        guard let b=try? JSONSerialization.data(withJSONObject:payload),let s=String(data:b,encoding:.utf8)else{return}
        js("window.macEvent && window.macEvent("+s+")")
    }
    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        guard frame.isMainFrame,frame.securityOrigin.host=="127.0.0.1",frame.securityOrigin.port==48261 else{completionHandler(nil);return}
        let panel=NSOpenPanel()
        panel.allowedContentTypes=[.jpeg,.png,.heic,.webP]
        panel.canChooseDirectories=false
        panel.allowsMultipleSelection=false
        panel.title="Выбрать обложку"
        panel.beginSheetModal(for: window){ result in completionHandler(result == .OK ? panel.urls : nil) }
    }
    func chooseSyncFolder(){
        let panel=NSOpenPanel()
        panel.canChooseDirectories=true
        panel.canChooseFiles=false
        panel.allowsMultipleSelection=false
        panel.canCreateDirectories=true
        panel.title="Папка проекта на Google Диске"
        panel.prompt="Выбрать"
        panel.directoryURL=fm.homeDirectoryForCurrentUser.appendingPathComponent("Library/CloudStorage")
        panel.beginSheetModal(for:window){ [weak self] result in
            if result == .OK,let url=panel.url{self?.send(["action":"syncFolder","path":url.path])}
        }
    }
    func chooseMedia(){
        let a=NSOpenPanel()
        a.title="Добавить исходники";a.prompt="Добавить";a.message="Выберите видеозаписи или папки со съёмками"
        a.canChooseDirectories=true;a.canChooseFiles=true;a.allowsMultipleSelection=true
        a.allowedContentTypes=[.movie,.video,.folder]+["mkv","webm","m4v","mts"].compactMap{UTType(filenameExtension:$0)}
        a.beginSheetModal(for:window){ [weak self] result in
            if result == .OK{self?.send(["action":"files","paths":a.urls.map{$0.path}])}
        }
    }
    func userContentController(_ userContentController:WKUserContentController,didReceive message:WKScriptMessage){
        guard message.frameInfo.isMainFrame,message.frameInfo.securityOrigin.host=="127.0.0.1",message.frameInfo.securityOrigin.port==48261,let m=message.body as? [String:Any]else{return}
        switch m["action"] as? String{
        case "choose":chooseMedia()
        case "syncFolder":chooseSyncFolder()
        case "googleLogin":
            guard let text=m["url"] as? String,let address=URL(string:text),
                  address.scheme=="https",address.host=="accounts.google.com",address.path.hasPrefix("/o/oauth2/"),
                  address.user==nil,address.password==nil,address.port==nil else{return}
            NSWorkspace.shared.open(address)
        case "copyCloud":
            guard let text=m["url"] as? String,text.range(of:"^https://drive[.]google[.]com/drive/folders/[a-zA-Z0-9_-]{12,128}$",options:.regularExpression) != nil else{return}
            NSPasteboard.general.clearContents()
            NSPasteboard.general.setString(text, forType:.string)
        case "providerDocs":
            let docs=["claude":"https://code.claude.com/docs/en/setup","antigravity":"https://antigravity.google/docs/cli/getting-started/","codex":"https://developers.openai.com/codex/cli/"]
            if let key=m["key"]as? String,let address=docs[key],let url=URL(string:address){NSWorkspace.shared.open(url)}
        case "folder":showFolder()
        case "sources":reveal(subdir:"Проверка исходников")
        case "result":reveal(subdir:"Выпуск")
        case "save":
            guard let vid=m["vid"]as? Int,vid>0,let name=m["name"]as? String else{return}
            let key=projectID()
            guard (m["project"] as? String ?? "")==key else{return}
            let panel=NSSavePanel();panel.allowedContentTypes=[.mpeg4Movie]
            panel.nameFieldStringValue=(name as NSString).lastPathComponent
            panel.beginSheetModal(for:window){ [weak self] answer in
                guard answer == .OK,let file=panel.url,let self=self else{return}
                var parts=URLComponents(url:self.base.appendingPathComponent("media/\(vid)/download"),resolvingAgainstBaseURL:false)!
                if !key.isEmpty {parts.queryItems=[URLQueryItem(name:"project",value:key)]}
                guard let u=parts.url else{return}
                URLSession.shared.downloadTask(with:u){source,response,error in
                    do{
                        guard let source=source,(response as? HTTPURLResponse)?.statusCode==200 else{throw CocoaError(.fileReadUnknown)}
                        if self.fm.fileExists(atPath:file.path){_=try self.fm.replaceItemAt(file,withItemAt:source)}else{try self.fm.moveItem(at:source,to:file)}
                        DispatchQueue.main.async{NSWorkspace.shared.activateFileViewerSelecting([file])}
                    }catch{DispatchQueue.main.async{self.send(["action":"error","message":"Не удалось сохранить файл."]) }}
                }.resume()
            }
        default:break
        }
    }
    func webView(_ webView:WKWebView,decidePolicyFor action:WKNavigationAction,decisionHandler:@escaping(WKNavigationActionPolicy)->Void){
        if let u=action.request.url,(u.host=="127.0.0.1" && u.port==48261 && u.scheme=="http")||u.absoluteString=="about:blank"{decisionHandler(.allow)}else{decisionHandler(.cancel)}
    }
    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) { webView.reload() }
    func projectID()->String{
        guard let u=view.url, let s=URLComponents(url:u,resolvingAgainstBaseURL:false)?.queryItems?.first(where:{$0.name=="project"})?.value,
              s.range(of:"^[0-9a-f]{32}$",options:.regularExpression) != nil else{return ""}
        return s
    }
    func reveal(subdir:String?=nil){
        let key=projectID(),desk=fm.homeDirectoryForCurrentUser.appendingPathComponent("Desktop",isDirectory:true)
        var folder=desk.appendingPathComponent("Питч вслепую")
        if !key.isEmpty{
            let path=support.appendingPathComponent("Проекты/\(key)/project.json")
            guard let d=try? Data(contentsOf:path),let j=try? JSONSerialization.jsonObject(with:d) as? [String:Any],
                  let out=j["desk"] as? String,j["id"] as? String==key else{return}
            folder=URL(fileURLWithPath:out,isDirectory:true).resolvingSymlinksInPath()
            guard folder.deletingLastPathComponent().standardizedFileURL.path==desk.appendingPathComponent("Монтажная").resolvingSymlinksInPath().standardizedFileURL.path else{return}
        }
        if let subdir=subdir,fm.fileExists(atPath:folder.appendingPathComponent(subdir).path){folder=folder.appendingPathComponent(subdir)}
        if !fm.fileExists(atPath:folder.path){send(["action":"error","message":"Папка появится после подготовки первого видео."]);return}
        NSWorkspace.shared.open(folder)
    }
    @objc func showFolder(){reveal()}
    @objc func projects(){window.makeKeyAndOrderFront(nil);js("document.getElementById('projects').click()")}
    @objc func newProject(){window.makeKeyAndOrderFront(nil);js("if(window.newProject)window.newProject()")}
    @objc func cloudProject(){js("document.getElementById('cloud').click()")}
    @objc func batchEdit(){js("if(window.massEdit)window.massEdit()")}
    @objc func hotkeys(){js("document.getElementById('keys').click()")}
    @objc func addNote(){js("if(typeof comment=='function')comment()")}
    @objc func play(){js("if(typeof toggle=='function')toggle()")}
    @objc func refresh(){view.reload()}
    func buildMenu(){
        let bar=NSMenu()
        func menu(_ label:String)->NSMenu {let item=NSMenuItem();bar.addItem(item);let m=NSMenu(title:label);item.submenu=m;return m}
        func add(_ m:NSMenu,_ title:String,_ action:Selector,_ key:String="",_ own:Bool=false){let item=m.addItem(withTitle:title,action:action,keyEquivalent:key);if own{item.target=self}}
        let app=menu(appName)
        add(app,"О программе «Монтажная»",#selector(NSApplication.orderFrontStandardAboutPanel(_:)));app.addItem(.separator())
        add(app,"Скрыть «Монтажную»",#selector(NSApplication.hide(_:)),"h")
        add(app,"Завершить «Монтажную»",#selector(NSApplication.terminate(_:)),"q")
        let file=menu("Проект")
        add(file,"Новый проект…",#selector(newProject),"n",true);add(file,"Открыть проект…",#selector(projects),"o",true);add(file,"Показать в Finder",#selector(showFolder),"",true)
        add(file,"Совместная работа…",#selector(cloudProject),"g",true)
        add(file,"Массовые правки…",#selector(batchEdit),"b",true)
        file.addItem(.separator());add(file,"Закрыть окно",#selector(NSWindow.performClose(_:)),"w")
        let edit=menu("Правка")
        for (title,name,key) in [("Отменить","undo:","z"),("Повторить","redo:","Z"),("Вырезать","cut:","x"),("Копировать","copy:","c"),("Вставить","paste:","v"),("Выделить всё","selectAll:","a")]{add(edit,title,NSSelectorFromString(name),key)}
        let watch=menu("Просмотр")
        add(watch,"Воспроизвести или остановить",#selector(play),"",true);add(watch,"Оставить замечание",#selector(addNote),"k",true);add(watch,"Обновить",#selector(refresh),"r",true)
        let win=menu("Окно");NSApp.windowsMenu=win;add(win,"Свернуть",#selector(NSWindow.performMiniaturize(_:)),"m");add(win,"Изменить масштаб",#selector(NSWindow.performZoom(_:)))
        let help=menu("Справка");add(help,"Горячие клавиши",#selector(hotkeys),"?",true)
        NSApp.mainMenu=bar
    }
}
let app=NSApplication.shared
let delegate=Studio()
app.setActivationPolicy(.regular)
app.delegate=delegate
app.run()
