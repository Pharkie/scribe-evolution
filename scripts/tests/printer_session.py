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
String getFormattedDateTime(){return "12:00";}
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
    int printWithHeader(String,String){assert(on && asks==4);++slips;return scenario=="write"?0:1;}
    void powerOffInternal(){on=false;}
} printerManager;
"""
main = r"""
int main(int argc,char**argv){
    assert(argc==2);
    scenario=argv[1];
    assert(printQueueBegin());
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
        print("Session tests passed", "simulated profile" if simulate else "locked board")
