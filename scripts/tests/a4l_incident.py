# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Offline incident reproduction at the reviewed revision. Never opens a device."""
from tempfile import TemporaryDirectory
from pathlib import Path
import subprocess as sp
def source(p): return sp.check_output(['git','show','862c791:src/'+p],text=True)
p=source('hardware/printer.cpp')
h=source('hardware/printer.h')
q=source('core/print_queue.cpp')
c=source('config/system_constants.h')
code=r'''
#include <cstdio>
#include <atomic>
#include <string>
#include <cassert>
#define LOG_WARNING(...)
#define LOG_ERROR(...)
#define LOG_NOTICE(...)
#define pdMS_TO_TICKS(a) (a)
#define pdTRUE 1
#define esp_task_wdt_add(...)
#define esp_task_wdt_delete(...)
#define finishTrackedPrint(...)
using String=std::string;
unsigned long now=3000;
unsigned long millis(){return now;}
void vTaskDelay(unsigned long t){now+=t;}
struct ManagerLock{ManagerLock(int,const char*,int){} bool isLocked(){return true;}};
struct ConfigScope{};
int replies[4],asks=0,prints=0,jobs=0;
int askRealTimeStatus(int,int i){++asks;return replies[i-1];}
''' + h[h.index('enum class PaperState'):h.index('class PrinterManager')] + '''
struct PrinterManager{
int mutex=0,uart=0;bool lastQueryAnswered=true;
std::atomic<uint32_t> paper{0};PaperState lastReading=PaperState::UNKNOWN;
PaperState paperState(){return PaperState(paper.load()&3);}
unsigned long paperOutSinceMs(){return paper.load()&~3u;}
PaperState queryStatus();
bool isReady(){return true;} int getPowerOnMs(){return 0;}
void probeDtrAfterPower(){} void initialize(){} void powerCycle(){} int dtrLevel(){return 0;}
int printWithHeader(String,String){printf("send at %lu ms, status bytes requested %d\\n",now,asks);prints++;return 4;}
} printerManager;
int printQueue=0; unsigned printQueueWaiting(){return jobs;}
int clearPrinterPowerMarkIfDue(int){return 0;}
bool isSafeMode(){return false;} String getFormattedDateTime(){return "";}
struct PrintJob{bool powerCycle=false;String timestamp,text;int trackingSlot=0;};
int xQueueReceive(int, PrintJob** j,unsigned long){if(!jobs)throw 1;--jobs;*j=new PrintJob;return 1;}
''' + c[c.index('static const unsigned long printerSettleMs'):c.index('static const bool printerDtrFlowControl')] + p[p.index('PaperState PrinterManager::queryStatus'):p.index('void PrinterManager::powerCycle')] + q[q.index('static bool jobSent'):q.index('const char *printSourceName')] + q[q.index('static bool quietEnoughToAsk'):q.index('bool startPrinterTask')] + '''
int main(){
auto check=[](int a,int b,int c,int d){replies[0]=a;replies[1]=b;replies[2]=c;replies[3]=d;return int(askPrinter());};
jobs=6;try{printerTaskMain(nullptr);}catch(int){}
assert(prints==6 && asks==0);
assert(!quietEnoughToAsk()); now+=30000;assert(quietEnoughToAsk());
for(int i=0;i<2;i++)printf("paper out %d\\n",check(26,50,18,114));
for(int i=0;i<2;i++)printf("silent %d\\n",check(-1,-1,-1,-1));
for(int i=0;i<2;i++)printf("partial %d\\n",check(18,-1,-1,-1));
for(int i=0;i<2;i++)printf("heat/voltage %d\\n",check(18,18,82,18));
for(int i=0;i<2;i++)printf("malformed %d\\n",check(0,0,0,0));
}
'''
print('0 unknown, 1 ready, 2 out, 3 error', flush=True)
with TemporaryDirectory() as directory:
    out = str(Path(directory) / 'review')
    sp.run(['c++','-std=c++17','-x','c++','-','-o',out],input=code,text=True,check=True)
    sp.run([out],check=True)
