# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Run the real queue task on a fake clock, GPIO, printer and one-slot RTOS."""
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess

root = Path(__file__).resolve().parents[2]


def without_includes(name):
    return "\n".join(line for line in (root / name).read_text().splitlines()
                     if not line.startswith(("#include", "#pragma once")))


stubs = r"""
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>
#include <atomic>
#include <cassert>
#include <initializer_list>
#define LOG_ERROR(...)
#define LOG_WARNING(...)
#define BOARD_PRINTER_DTR_PIN 1
bool pairedSetting=false;
constexpr bool mqttReceiptsEnabled=true; // Only adds why a slip was refused
const char *NVS_BENCH_NAMESPACE="scribe-bench", *NVS_BENCH_STARTUP="auto";
struct Preferences {
    bool begin(const char*,bool readOnly){assert(readOnly); return true;}
    bool getBool(const char*,bool fallback){assert(!fallback); return pairedSetting;}
    void end(){}
};
constexpr unsigned printerPowerGuardMs=3000, maxSlipBytes=1208;
constexpr uint32_t printerPaperCheckIntervalMs=5000, printerPaperCheckMaxBackoffMs=30000;
void xTaskNotifyGive(void*){}
void ulTaskNotifyTake(int,unsigned){}
#define pdMS_TO_TICKS(t) (t)
#include <functional>
#include <memory>
#include <mutex>
#include <vector>
std::vector<std::string> sent;
constexpr unsigned printerApprovalMs=30000, printerSettleMs=2000, printQueueDepth=1;
constexpr int pdTRUE=1, pdPASS=1, ESP_OK=0, portMAX_DELAY=-1;
constexpr int printerTaskStackBytes=1, printerTaskPriority=1;
struct String:std::string {
    using std::string::string;
    bool isEmpty() const { return empty(); }
};
using TaskHandle_t=void*;
using QueueHandle_t=void*;
struct ConfigScope {};
enum struct PrintHistory { Failed, Sent };
PrintHistory tracked = PrintHistory::Failed;
void finishTrackedPrint(int slot,PrintHistory state) { assert(slot==7);tracked=state; }
int q;
void *pending=nullptr;
void *xQueueCreate(int n,int){assert(n==1);return &q;}
int xQueueSend(void*,void *job,int){assert(!pending);memcpy(&pending,job,sizeof pending);return 1;}
int xQueueReceive(void*,void *job,int){memcpy(job,&pending,sizeof pending);pending=nullptr;return 1;}
int xTaskCreatePinnedToCore(void(*)(void*),const char*,int,void*,int,void**task,int){*task=&q;return 1;}
int esp_task_wdt_add(void*){return 0;}
void esp_task_wdt_delete(void*){}
void esp_task_wdt_reset(){}
void vTaskDelete(void*){}
void clearPrinterPowerMarkIfDue(unsigned long){}
// Runs between the queue's first look and its lock
std::function<void()> meanwhile;
String getFormattedDateTime(){if(auto run=std::move(meanwhile)){meanwhile=nullptr;run();}return "12:00";}
struct {void printf(const char*,...){} } Serial;
std::string scenario;
bool isSafeMode(){return scenario=="safe";}
bool printerLeftOff(){return scenario=="restart";}
unsigned long now=0;
unsigned long millis(){return now;}
uint32_t esp_random(){return 0x12345679;}
void confirmPrinterJob(const char*);
void delay(int ms){
    now+=ms;
    if (ms==10) confirmPrinterJob(scenario=="expired"?"CONFIRM ABCD":"CONFIRM 12345679");
}
int digitalRead(int){return scenario=="stuck" || now<2100 ? 1 : 0;}
int power=0, slips=0, asks=0;
struct Uart { int available(){return scenario=="extra";} } mock;
struct {
    std::atomic<uint32_t> paper{0};
    Uart *uart=&mock;
    bool on=false;
    bool prepareBody(const String &text,String &body){body=text;return text!="invalid";}
    bool beginPaired(){on=true;power++;return true;}
    bool openExchange(){return on;}
    int diagnostics=0;
    PaperState readStatus4(PrinterSafety::Fault &){assert(on); ++diagnostics; return PaperState::IN;}
    int errors=0;
    int readStatusByte(int n){
        if(n==3) {
            ++errors;
            if(scenario=="silent")return PrinterSafety::noReply;
            return scenario=="hot" ? 0x52 : scenario=="no-status" ? -1 :
                   scenario=="voltage" ? 0x32 : scenario=="cutter" ? 0x1a : 0x12;
        }
        assert(n==4);
        assert(on);
        ++asks;
        now+=200;
        if(scenario=="silent")return PrinterSafety::noReply;
        if(scenario=="zero") return 0;
        return scenario=="empty" ? 0x72 : scenario=="error" ? -1 : 0x12;
    }
    bool endExchange(PaperState state,bool attempted){if(attempted && state==PaperState::ERROR) on=false;return on;}
    bool canCheckAgain(){return on;}
    PaperState paperState(){return PaperState(paper.load()&3u);}
    void initialize(){on=true;power++;}
    bool isReady(){return on;}
    unsigned long getPowerOnMs(){return 0;}
    PaperState queryStatus(){
        assert(on && !slips);
        return PrinterSafety::preflight([](int n){
            asks++;
            if(scenario=="out" && n==4)return 0x72;
            if(scenario=="hot" && n==3)return 0x52;
            if(scenario=="partial" && n==2)return -1;
            if(scenario=="corrupt")return 0;
            return 0x12;
        });
    }
    int printWithHeader(String,String body){
        sent.push_back(body);
        static_assert(PrinterSafety::feedLines == 1, "one blank line after every slip");
        assert(on && (pairedSetting || asks==4));
        ++slips;
        return scenario=="write" ? 0 : (body=="joke" || body=="two" ? 3 : 2) + PrinterSafety::feedLines;
    }
    void powerOffInternal(){on=false;}
} printerManager;
"""
main = r"""
int main(int argc,char**argv){
    assert(argc==2);
    scenario=argv[1];
    pairedSetting=scenario.rfind("paired",0)==0;
    if(scenario=="paired-safe")scenario="safe";
    if(scenario=="paired-restart")scenario="restart";
    assert(printQueueBegin());
    if(pairedSetting && !isSafeMode() && !printerLeftOff() && !PrinterSafety::revA.verified()){
        assert(startPrinterTask() && !power && !asks && !requestPaperCheck());
        assert(PrinterSession::beginPaired());
        phase.store(Phase::Available);
        assert(pairedStep()==0);
        assert(asks==1 && !slips && printerManager.paperState()==PaperState::IN);
        assert(printerManager.errors==0);
        if (scenario=="paired-silent" || scenario=="paired-rejected" || scenario=="paired-zero") {
            scenario=scenario=="paired-silent"?"silent":scenario=="paired-zero"?"zero":"error";
            now+=5000;
            pairedStep();
            assert(printActivity()==PrintActivity::WaitingForReply && printQueuePaused());
            assert(printerManager.paperState()==PaperState::ERROR && !slips);
            assert(lastPrinterReply()==(scenario=="silent"?PrinterSafety::noReply:scenario=="zero"?0:-1));
            assert(enqueuePrint("held",PrintSource::WEB,7));
            now+=30000;
            pairedStep();
            assert(printActivity()==PrintActivity::WaitingForReply && !slips && printQueueWaiting()==1);
            scenario="loaded";
            now+=30000;
            pairedStep();
            assert(printActivity()==PrintActivity::Idle && !printQueuePaused() && !slips);
            pairedStep();
            assert(slips==1 && !printQueueWaiting());
            return 0;
        }
        if (scenario=="paired-fault") {
            assert(enqueuePrint("one",PrintSource::WEB,7));
            assert(enqueuePrint("two",PrintSource::MQTT,7));
            for (auto fault:{"hot","no-status","silent","voltage","cutter"}) {
                scenario=fault;
                pairedStep();
                assert(printActivity()==PrintActivity::Failed);
                assert(!slips && asks==1 && printQueuePaused() && printQueueWaiting()==2);
                assert(std::string(printerFaultName())==(scenario=="voltage" ? "unrecoverable" :
                         scenario=="cutter" ? "cutter" : "temperatureOrVoltage"));
                now+=30000;
            }
            scenario="empty";
            pairedStep();
            assert(!printerFaultName() && printQueuePaused() && !slips);
            now+=30000;
            scenario="loaded";
            pairedStep();
            assert(!printQueuePaused() && !slips);
            scenario="no-status";
            pairedStep();
            assert(!slips && std::string(printerFaultName())=="statusUnavailable");
            assert(printActivity()==PrintActivity::WaitingForReply);
            now+=30000;
            scenario="loaded";
            pairedStep();
            pairedStep();
            assert(slips==1 && pairedStep()==500);
            now+=500;
            pairedStep();
            assert(slips==2 && !printQueueWaiting() && !printerFaultName());
            assert((sent==std::vector<std::string>{"one","two"}));
            assert(printerManager.errors==10);
            assert(pairedStep()==1000);
            return 0;
        }
        scenario="empty";
        assert(pairedStep()==5000);
        now+=4999;
        assert(pairedStep()==1 && asks==1);
        now++;
        pairedStep();
        assert(asks==2 && !slips && printQueuePaused() && !printQueueWaiting());
        scenario="loaded";
        now+=5000;
        pairedStep();
        assert(asks==3 && !slips && !printQueuePaused());
        assert(requestPaperCheck() && !requestPaperCheck());
        pairedStep();
        assert(asks==4 && !slips && !paperCheckRunning());
        assert(requestStatus4() && !requestStatus4() && !requestPaperCheck());
        pairedStep();
        assert(printerManager.diagnostics==1 && asks==4 && !slips && !paperCheckRunning());
        assert(!enqueuePrint(String(maxSlipBytes+1,'x'),PrintSource::MQTT,7));
        assert(enqueuePrint("invalid",PrintSource::WEB,7));
        pairedStep();
        assert(!printQueueWaiting() && asks==4 && !slips && !printerBlockReason());
        scenario="empty";
        for(auto text:{"news","joke","news2","message","joke2"})
            assert(enqueuePrint(text,PrintSource::MQTT,7));
        pairedStep();
        assert(asks==5 && !slips && printQueuePaused() && printQueueWaiting()==5);
        assert(!requestStatus4() && printerManager.diagnostics==1);
        assert(pairedStep()==5000);
        assert(enqueuePrint("six",PrintSource::AP_DETAILS,7));
        // Why a slip was refused: a full queue, seen before or under the lock
        bool full=true;
        assert(enqueuePrint("seven",PrintSource::CONTENT,7,&full) && !full);
        meanwhile=[]{assert(enqueuePrint("eight",PrintSource::BUTTON,7));};
        assert(!enqueuePrint("late",PrintSource::MQTT,7,&full) && full);
        full=false;
        assert(!enqueuePrint("full",PrintSource::WEB,7,&full) && full);
        assert(!enqueuePrint(String(maxSlipBytes+1,'x'),PrintSource::MQTT,7,&full) && !full);
        WaitingSlip list[pairedQueueDepth];
        assert(snapshotPrintQueue(list)==8 && list[0].text=="news" && list[4].text=="joke2");
        assert(list[5].text=="Private Wi-Fi setup slip");
        now+=5000;
        scenario="loaded";
        pairedStep();
        assert(!printQueuePaused() && !slips);
        for(int i=1;i<=8;i++){
            pairedStep();
            assert(slips==i && tracked==PrintHistory::Sent);
            unsigned expected=i==2 ? 1000 : 500;
            assert(pairedStep()==expected);
            now+=expected-1;
            assert(pairedStep()==1);
            now++;
        }
        assert((sent==std::vector<std::string>{"news","joke","news2","message","joke2","six","seven","eight"}));
        assert(!printQueueWaiting() && asks==14);
        assert(enqueuePrint("silent",PrintSource::WEB,7));
        scenario="error";
        pairedStep();
        assert(printQueueWaiting()==1 && printQueuePaused() && asks==15);
        for(auto wait:{5000,10000,20000,30000}) {
            assert(pairedStep()==unsigned(wait));
            now+=wait;
            pairedStep();
            assert(printQueueWaiting()==1 && printQueuePaused() && slips==8);
        }
        assert(asks==19 && pairedStep()==30000);
        scenario="loaded";
        now+=30000;
        pairedStep();
        assert(asks==20 && slips==8 && !printQueuePaused());
        scenario="write";
        pairedStep();
        assert(slips==9 && tracked==PrintHistory::Failed && !printerManager.on);
        lastFault.store(PrinterFault::TemperatureOrVoltage);
        assert(!printerFaultName() && printerBlockReason());
        assert(!requestPaperCheck() && !enqueuePrint("retry",PrintSource::WEB,7,&(full=true)) && !full);
        now+=60000;
        assert(pairedStep()==uint32_t(portMAX_DELAY) && asks==21 && slips==9);
        return 0;
    }
    confirmPrinterJob("CONFIRM 12345679");
    assert(!approved.load());
    if(!PrinterSafety::revA.verified() || isSafeMode() || printerLeftOff()){
        assert(!startPrinterTask());
        for(auto source:{PrintSource::WEB,PrintSource::BUTTON,PrintSource::MQTT,PrintSource::CONTENT})
            assert(!enqueuePrint("job",source));
        assert(!power && !asks && !slips && !pending);
        return 0;
    }
    assert(startPrinterTask());
    assert(enqueuePrint("job",PrintSource::WEB,7));
    for(int i=0;i<6;i++)assert(!enqueuePrint("second",PrintSource::MQTT));
    assert(!power && !slips && !asks);
    printerTaskMain(nullptr);
    assert(!printerManager.on && !pending && !printQueueWaiting());
    assert(!enqueuePrint("retry",PrintSource::WEB));
    assert((tracked==PrintHistory::Sent)==(scenario=="ok"));
    if(scenario=="expired")assert(!power && !asks && !slips);
    if(scenario=="hot" || scenario=="corrupt")assert(asks==1 && !slips);
    if(scenario=="partial")assert(asks==2 && !slips);
    if(scenario=="out")assert(asks==3 && !slips);
    if(scenario=="ok")assert(slips==1 && asks==4 && now==2600);
    assert(slips<=1 && power<=1 && asks<=4);
}
"""
policy = without_includes("src/hardware/PrinterSafety.h")
queue = without_includes("src/core/print_queue.h") + "\n" + without_includes("src/core/print_queue.cpp")
with TemporaryDirectory() as directory:
    binary = Path(directory) / "session"
    for simulate in [False, True]:
        profile = policy
        if simulate:
            profile = policy.replace("revA{false, false, -1, 0}", "revA{true, true, 0, 5000}")
            assert profile != policy
        subprocess.run(["c++", "-std=c++17", "-x", "c++", "-", "-o", binary],
                       input=stubs.replace("#define LOG_ERROR", profile + "\n#define LOG_ERROR") + "\n" + queue + "\n" + main,
                       check=True, text=True)
        for case in "safe restart expired out hot partial corrupt write stuck extra ok".split():
            subprocess.run([binary, case], check=True, timeout=3)
        if not simulate:
            for case in ("paired","paired-silent","paired-rejected","paired-zero","paired-safe","paired-restart","paired-fault"):
                subprocess.run([binary, case], check=True, timeout=3)
        print("Session tests passed", "simulated profile" if simulate else "locked board")
