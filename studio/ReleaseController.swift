import Cocoa
import WebKit
import Sparkle

/// Sparkle authenticates both the appcast and the archive with the public key in Info.plist.
/// Only an explicit Install action may start a download. Checks never interrupt a review.
@MainActor
final class ReleaseController: NSObject, SPUUpdaterDelegate {
    private unowned let app: Studio
    private var driver: SPUStandardUpdaterController?
    private var probeTime=Date.distantPast
    private var manual=false
    private var installing=false
    private var preflight=false
    private var relaunch: (() -> Void)?
    private var waiting=false
    private var offered=""
    private var timer:Timer?
    private let interval:TimeInterval=3600
    init(_ app:Studio){ self.app=app; super.init() }
    func start(){
        guard driver==nil else{return}
        driver=SPUStandardUpdaterController(startingUpdater:true,updaterDelegate:self,userDriverDelegate:nil)
        timer=Timer.scheduledTimer(withTimeInterval:interval,repeats:true){ [weak self] _ in
            DispatchQueue.main.async{ self?.checkIfDue() }
        }
        checkIfDue()
    }
    func checkIfDue(){
        if Date().timeIntervalSince(probeTime)>interval-1 {check(manual:false)}
    }
    func check(manual:Bool){
        guard let updater=driver?.updater,!updater.sessionInProgress,!installing,!preflight else{
            if manual{publish("Проверка уже идёт.")}
            return
        }
        probeTime=Date()
        self.manual=manual
        if manual{publish("Проверяю обновления…")}
        updater.checkForUpdateInformation()
    }
    func publish(_ message:String=""){
        let payload:[String:Any]=["version":offered,"busy":installing || preflight,"message":message]
        let code="if(window.studioRelease) window.studioRelease(payload);"
        app.view.callAsyncJavaScript(code,arguments:["payload":payload],in:nil,in:.page,completionHandler:nil)
    }
    private func withStatus(_ prepare:Bool,_ completion:@escaping (Bool,String,Bool)->Void){
        if app.animationWindow?.isVisible==true{
            completion(false,"Сначала закрой окно анимации.",false)
            return
        }
        let code="""
        if (!window.studioUpdateReady) return {ready:false,reason:'Сначала открой проект.'};
        return await window.studioUpdateReady(prepare);
        """
        app.view.callAsyncJavaScript(code,arguments:["prepare":prepare],in:nil,in:.page){ result in
            guard case .success(let value)=result, let response=value as? [String:Any] else {
                completion(false,"Пока не удалось сохранить проект перед обновлением.",false)
                return
            }
            completion(response["ready"] as? Bool == true,response["reason"] as? String ?? "",response["failed"] as? Bool == true)
        }
    }
    func install(){
        guard !offered.isEmpty,!installing,!preflight,let updater=driver?.updater,!updater.sessionInProgress else{return}
        preflight=true
        publish()
        withStatus(false){ [weak self] ready,message,_ in
            guard let self=self else{return}
            self.preflight=false
            guard ready else{self.publish(message);return}
            self.installing=true
            self.publish()
            updater.checkForUpdates()
        }
    }
    private func stageRelaunch(){
        guard relaunch != nil else{return}
        withStatus(true){[weak self] ready,message,failed in
            guard let self=self,let callback=self.relaunch else{return}
            if ready{
                self.app.preparedForQuit=true
                self.relaunch=nil
                callback()
            }else{
                if !self.waiting || failed {self.publish(message)}
                self.waiting=true
                DispatchQueue.main.asyncAfter(deadline:.now()+(failed ? 30.0:2.0)){[weak self] in self?.stageRelaunch()}
            }
        }
    }
    func updater(_ updater:SPUUpdater,didFindValidUpdate item:SUAppcastItem){
        offered=item.displayVersionString
        publish(manual ? "Доступна версия "+offered : "")
        manual=false
    }
    func updaterDidNotFindUpdate(_ updater:SPUUpdater,error:Error){
        offered=""
        publish(manual ? "Установлена последняя совместимая версия." : "")
        manual=false
    }
    func updater(_ updater:SPUUpdater,shouldPostponeRelaunchForUpdate item:SUAppcastItem,
                 untilInvokingBlock installHandler:@escaping ()->Void)->Bool{
        // Recheck because a different part may have started rendering during download.
        relaunch=installHandler
        waiting=false
        stageRelaunch()
        return true
    }
    func updater(_ updater:SPUUpdater,didFinishUpdateCycleFor updateCheck:SPUUpdateCheck,error:Error?){
        guard relaunch==nil,!app.preparedForQuit else{return}
        let failed=error != nil && (error as NSError?)?.code != 1001
        if failed{offered=""}
        let message=manual && failed ? "Не удалось проверить обновления. Попробуй позже." : ""
        manual=false
        installing=false
        publish(message)
    }
    func updater(_ updater:SPUUpdater,didAbortWithError error:Error){
        guard (error as NSError).code != 1001 else{return}
        if app.preparedForQuit || relaunch != nil{
            app.preparedForQuit=false
            relaunch=nil
            app.js("window.studioCancelUpdate?.()")
        }
        installing=false
    }
}
