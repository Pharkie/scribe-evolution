# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Exercise the actual bench sketch with simulated GPIO, native USB and time."""
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess

ROOT = Path(__file__).resolve().parents[2]
FAKE = r"""
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <string>
#include <vector>
#include <config/boards/esp32s3_custom_pcb.h>
using gpio_num_t = int;
constexpr int ESP_OK=0, GPIO_MODE_INPUT_OUTPUT=3, INPUT=1, OUTPUT=2, LOW=0;
uint32_t us=0;
uint32_t micros() { return us; }
uint32_t millis() { return us/1000; }
void delay(uint32_t ms) { us+=ms*1000; }
unsigned esp_random() { return 0xA1234; }
int esp_reset_reason() { return 1; }
struct esp_timer_create_args_t { void (*callback)(void*); const char *name; };
using esp_timer_handle_t=void*;
using portMUX_TYPE = int;
constexpr int portMUX_INITIALIZER_UNLOCKED=0, GPIO_PULLDOWN_ENABLE=1;
void portENTER_CRITICAL(int *lock){assert(!*lock); *lock=1;}
void portEXIT_CRITICAL(int *lock){assert(*lock); *lock=0;}
struct gpio_config_t { uint64_t pin_bit_mask; int mode, pull_down_en; };
uint32_t expectedUs=4000000;
bool saved=false, storeError=false;
struct Preferences {
    bool begin(const char*,bool){return true;}
    bool getBool(const char*,bool){return saved;}
    int putBool(const char*,bool b){if(storeError)return 0; saved=b;return 1;}
};
bool immediate=false;
bool failTimer=false, failSetup=false, timed=false;
int pad=1, starts=0, inputs=0;
void (*alarm_fn)(void*);
int esp_timer_create(esp_timer_create_args_t *args, void**) {
    alarm_fn=args->callback;
    return failSetup ? 1 : 0;
}
int esp_timer_start_once(void*, uint64_t t) {
    assert(!pad && t==expectedUs);
    timed=!failTimer;
    if (immediate) alarm_fn(nullptr);
    return failTimer ? 1 : 0;
}
int gpio_set_level(int p,int value) {
    assert(p==BOARD_EFUSE_PRINTER_PIN);
    if(value){ assert(timed || saved); ++starts; }
    pad=value; return 0;
}
int gpio_config(gpio_config_t *config) {
    assert(config->pin_bit_mask==(1ULL << BOARD_EFUSE_PRINTER_PIN));
    assert(config->mode==GPIO_MODE_INPUT_OUTPUT && !pad && config->pull_down_en);
    return 0;
}
int gpio_get_level(int p){ assert(p==BOARD_EFUSE_PRINTER_PIN); return pad; }
void pinMode(int p,int mode) {
    if (p==BOARD_EFUSE_LED_PIN) {assert(mode==OUTPUT); return;}
    assert(mode==INPUT);
    if (p==BOARD_PRINTER_TX_PIN) inputs|=1;
    if (p==BOARD_PRINTER_RX_PIN) inputs|=2;
    if (p==BOARD_PRINTER_DTR_PIN) inputs|=4;
}
void digitalWrite(int pin,int value){assert(pin==BOARD_EFUSE_LED_PIN && !value);}
struct Console {
    bool online=true;
    std::string rx;
    operator bool() const {return online;}
    int available() {return int(rx.size());}
    int read() {int c=rx.front(); rx.erase(0,1); return c;}
    void begin(int) {}
    std::string output;
    void println(const char* s) {output+=s;output+="\n";}
    template<class... Args> void printf(const char *format,Args... args) {
        char buf[256];
        snprintf(buf,sizeof(buf),format,args...);
        output+=buf;
    }
} Serial;
int writes=0;
bool driving=false, partial=false;
constexpr int UART_NUM_1=1, UART_DATA_8_BITS=8, UART_PARITY_DISABLE=0,
    UART_STOP_BITS_1=1, UART_HW_FLOWCTRL_DISABLE=0, UART_SCLK_APB=1, GPIO_MODE_INPUT=1;
struct uart_config_t { int baud_rate, data_bits, parity, stop_bits, flow_ctrl, source_clk; };
int uart_param_config(int n, uart_config_t *cfg) {
    assert(n==1 && cfg->baud_rate==9600 && cfg->data_bits==8 && !cfg->parity && cfg->stop_bits==1);
    return 0;
}
int uart_driver_install(int,int,int,int,void*,int){return 0;}
bool paperTest=false;
bool lidTest=false, pinError=false, waitError=false, readError=false;
std::vector<uint8_t> pending, reply={0x12};
uint32_t txAt=0, lag=0;
int pdMS_TO_TICKS(int ms){return ms;}
int uart_wait_tx_done(int,int){return waitError ? -1 : 0;}
int uart_read_bytes(int,uint8_t *buf,int len,int timeout){
    assert(timeout==0);
    if(!driving && readError) return -1;
    if(!driving && millis()-txAt<lag) return 0;
    auto &v=driving ? pending : reply;
    int n=v.size();
    assert(n<=len);
    for(int i=0;i<n;i++) buf[i]=v[i];
    v.clear();
    return n;
}
int uart_set_pin(int n,int tx,int rx,int rts,int cts) {
    assert(pad && n==1 && tx==BOARD_PRINTER_TX_PIN && rx==(paperTest ? BOARD_PRINTER_RX_PIN : -1) && rts==-1 && cts==-1);
    driving=true; return pinError ? -1 : 0;
}
int gpio_set_direction(int pin,int mode){
    assert(pin==BOARD_PRINTER_TX_PIN && mode==GPIO_MODE_INPUT); driving=false; return 0;
}
int uart_tx_chars(int n,const char *data,int size){
    assert(n==1 && pad && driving && (paperTest || !writes) && std::string(data,size)==(paperTest ? (lidTest ? "\x10\x04\x02" : "\x10\x04\x04") : "Hello Adam!\n\n\n\n"));
    txAt=millis(); ++writes; return partial ? size-1 : size;
}
"""
TEST = r"""
#include "rail-bench/main.cpp"
void send(std::string s) {
    Serial.output.clear();
    Serial.rx=s+"\n";
    while(Serial.available()) loop();
}
int main(int argc,char **argv) {
    assert(argc==2);
    std::string mode=argv[1];
    immediate=mode=="immediate";
    failTimer=mode=="timer";
    failSetup=mode=="setup";
    saved=mode=="startup";
    setup();
#ifdef SCRIBE_ONE_LINE
    if (mode.rfind("paper",0)==0 || mode.rfind("lid",0)==0) {
        paperTest=true;
        lidTest=mode.rfind("lid",0)==0;
        send("READ PAPER");
        assert(!writes && !pad);
        send("STARTUP ON");
        std::string expect="DECODE paper=IN";
        if(mode=="paperout"){reply={0x72}; expect="DECODE paper=OUT";}
        if(mode=="paperboth"){reply={0x7e}; expect="DECODE paper=OUT";}
        if(mode=="papernear"){reply={0x1e}; expect="DECODE paper=NEAR";}
        if(mode=="paperbad"){reply={0}; expect="invalid_fixed_bits";}
        if(mode=="paperbits"){reply={0x32}; expect="invalid_paper_bits";}
        if(mode=="papersilent"){reply.clear(); expect="timeout";}
        if(mode=="paperextra"){reply={0x12,0x00,0xff}; expect="extra_bytes";}
        if(mode=="paperstale"){pending={0x00,0xfe}; expect="pending_before_tx";}
        if(mode=="paperlate"){lag=172; expect="late_reply";}
        if(mode=="paperread"){readError=true; expect="rx_read_error";}
        if(mode=="paperpin"){pinError=true; expect="pin_setup";}
        if(mode=="paperwait"){waitError=true; expect="tx_wait_failed";}
        if(mode=="paperpartial"){partial=true; expect="short_write";}
        if(mode=="lidclosed") expect="DECODE lid=CLOSED shortage=0";
        if(mode=="lidopen"){reply={0x16}; expect="DECODE lid=OPEN shortage=0";}
        if(mode=="lidempty"){reply={0x32}; expect="DECODE lid=CLOSED shortage=1";}
        if(mode=="lidboth"){reply={0x36}; expect="DECODE lid=OPEN shortage=1";}
        send(lidTest ? "READ LID" : "READ PAPER");
        assert(!driving && writes==((mode=="paperstale" || pinError) ? 0 : 1));
        assert(Serial.output.find(expect)!=std::string::npos);
        assert(Serial.output.find(lidTest ? "hex=100402" : "hex=100404")!=std::string::npos);
        assert(bool(pad)==(expect.find("DECODE")==0));
        if(mode=="paperextra") assert(Serial.output.find("hex=1200FF")!=std::string::npos);
        if(mode=="paperstale") assert(Serial.output.find("hex=00FE")!=std::string::npos);
        if(mode=="paperlate") assert(Serial.output.find("first_ms=172")!=std::string::npos);
        if(pad) {
            lidTest=false;
            reply={0x72};
            send("READ PAPER");
            assert(pad && writes==2 && Serial.output.find("paper=OUT")!=std::string::npos);
            reply={0x12};
            send("READ PAPER");
            assert(pad && writes==3 && Serial.output.find("paper=IN")!=std::string::npos);
            pending={0};
            send("READ PAPER");
            assert(!pad && !driving && writes==3 && Serial.output.find("pending_before_tx")!=std::string::npos);
        }
        const int before=writes;
        send("STARTUP ON");
        send("READ PAPER");
        assert(!pad && writes==before);
        return 0;
    }
    if (mode=="startup" || mode=="save" || mode=="storefail") {
        if (!saved) {
            assert(!pad);
            storeError=mode=="storefail";
            send("STARTUP ON");
            if(storeError){assert(!pad && !saved);return 0;}
        }
        assert(pad && saved && !timed);
        Serial.online=false; us+=90000000; loop();
        Serial.online=true; send("STATUS");
        assert(pad && !writes && !driving);
        send("OFF"); assert(!pad && saved);
        send("STARTUP ON"); assert(pad);
        send("STARTUP OFF"); assert(!pad && !saved && !writes);
        return 0;
    }
#endif
    assert(!pad && !starts && inputs==7);
    send("STATUS");
    send("PULSE 000A1234");
    assert(!starts);
#ifdef SCRIBE_ONE_LINE
    if (mode.rfind("manual",0)==0) {
        send("ARM ONE LINE");
        send("ARM MANUAL");
        assert(!pad && !driving);
        expectedUs=60000000;
        send("MANUAL 000A1234");
        assert(pad && !writes && !driving);
        us+=2100000; loop(); assert(pad && !writes && !driving);
        us+=57000000; loop(); assert(pad && !writes && !driving);
        if(mode=="manualabort") send("OFF");
        if(mode=="manualloss") Serial.online=false;
        if(mode=="manualtimer") alarm_fn(nullptr);
        if(mode=="manual") us+=1000000;
        loop();
        assert(!pad && !writes && !driving && starts==1);
        return 0;
    }
    send("ARM MANUAL");
    if (mode.rfind("print",0)==0) {
        send("ARM ONE LINE");
        assert(!pad && !driving);
        send("PRINT 000A1234");
        assert(pad && !writes && !driving);
        if(mode=="printabort") send("OFF");
        if(mode=="printcut") alarm_fn(nullptr);
        if(mode=="printloss") Serial.online=false;
        partial=mode=="printpartial";
        us+=mode=="printlate"?2300000:2000000;
        loop(); loop();
        assert(writes==(mode=="print" || partial));
        if(mode!="print") assert(!pad && !driving);
        alarm_fn(nullptr); loop();
        assert(!pad && !driving);
        Serial.online=true;
        send("ARM ONE LINE"); send("PRINT 000A1234");
        assert(!pad && starts==1);
        return 0;
    }
#endif
    send("ARM POWER ONLY");
    assert(!pad && !starts);
    if (mode=="expire") us+=10000000;
    if (mode=="detach") {Serial.online=false; loop(); Serial.online=true;}
    if (mode=="invalid") send(std::string("PULSE 000A1234")+char(0));
    if (mode=="overlong") send(std::string(80,'A'));
    if (mode=="wrong") send("PULSE 000A1235");
    send("PULSE 000A1234");
    if (immediate || mode=="timer" || mode=="setup" || mode=="expire" || mode=="detach" ||
        mode=="wrong" || mode=="invalid" || mode=="overlong") {
        assert(!pad && !starts); return 0;
    }
    assert(pad && starts==1);
    us+=2000000; loop(); assert(!writes && !driving);
    if (mode=="callback") {alarm_fn(nullptr); assert(!pad); loop();}
    else if (mode=="deadline") {us+=4000000; loop();}
    else if (mode=="loss") {Serial.online=false; loop(); Serial.online=true;}
    else if (mode=="abort") send("OFF");
    else assert(false);
    assert(!pad);
    send("ARM POWER ONLY");
    send("PULSE 000A1234");
    assert(!pad && starts==1);
}
"""
with TemporaryDirectory() as path:
    tmp = Path(path)
    (tmp / 'driver').mkdir()
    for name in ('Preferences.h', 'driver/uart.h', 'driver/gpio.h', 'esp_timer.h', 'esp_system.h'):
        (tmp / name).touch()
    (tmp / 'Arduino.h').write_text(FAKE)
    (tmp / 'test.cpp').write_text(TEST)
    exe = tmp / 'rail'
    subprocess.run(['c++', '-std=c++17', '-I', tmp, '-I', ROOT / 'src',
                    '-I', ROOT / 'scripts', tmp / 'test.cpp', '-o', exe], check=True)
    for case in 'setup timer immediate wrong invalid overlong expire detach callback deadline loss abort'.split():
        subprocess.run([exe, case], check=True, timeout=3)
        print('PASS', case)

    subprocess.run(['c++', '-std=c++17', '-DSCRIBE_ONE_LINE', '-I', tmp, '-I', ROOT / 'src',
                    '-I', ROOT / 'scripts', tmp / 'test.cpp', '-o', exe], check=True)
    for case in 'paper paperout paperboth papernear paperbad papersilent paperextra paperstale paperbits paperlate paperread paperpin paperwait paperpartial lidclosed lidopen lidempty lidboth startup save storefail manual manualabort manualloss manualtimer callback print printabort printcut printloss printpartial printlate'.split():
        subprocess.run([exe, case], check=True, timeout=3)
        print('PASS one-line', case)
