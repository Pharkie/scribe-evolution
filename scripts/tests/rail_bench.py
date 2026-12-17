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
bool immediate=false;
bool failTimer=false, failSetup=false, timed=false;
int pad=1, starts=0, inputs=0;
void (*alarm_fn)(void*);
int esp_timer_create(esp_timer_create_args_t *args, void**) {
    alarm_fn=args->callback;
    return failSetup ? 1 : 0;
}
int esp_timer_start_once(void*, uint64_t t) {
    assert(!pad && t==4000000);
    timed=!failTimer;
    if (immediate) alarm_fn(nullptr);
    return failTimer ? 1 : 0;
}
int gpio_set_level(int p,int value) {
    assert(p==BOARD_EFUSE_PRINTER_PIN);
    if(value){ assert(timed); ++starts; }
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
    void println(const char*) {}
    template<class... Args> void printf(const char*,Args...) {}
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
int uart_set_pin(int n,int tx,int rx,int rts,int cts) {
    assert(pad && n==1 && tx==BOARD_PRINTER_TX_PIN && rx==-1 && rts==-1 && cts==-1);
    driving=true; return 0;
}
int gpio_set_direction(int pin,int mode){
    assert(pin==BOARD_PRINTER_TX_PIN && mode==GPIO_MODE_INPUT); driving=false; return 0;
}
int uart_tx_chars(int n,const char *data,int size){
    assert(n==1 && pad && driving && !writes && std::string(data,size)=="Hello Adam!\n\n\n\n");
    ++writes; return partial ? size-1 : size;
}
"""
TEST = r"""
#include "rail-bench/main.cpp"
void send(std::string s) {
    Serial.rx=s+"\n";
    while(Serial.available()) loop();
}
int main(int argc,char **argv) {
    assert(argc==2);
    std::string mode=argv[1];
    immediate=mode=="immediate";
    failTimer=mode=="timer";
    failSetup=mode=="setup";
    setup();
    assert(!pad && !starts && inputs==7);
    send("STATUS");
    send("PULSE 000A1234");
    assert(!starts);
#ifdef SCRIBE_ONE_LINE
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
    for name in ('driver/uart.h', 'driver/gpio.h', 'esp_timer.h', 'esp_system.h'):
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
    for case in 'callback print printabort printcut printloss printpartial printlate'.split():
        subprocess.run([exe, case], check=True, timeout=3)
        print('PASS one-line', case)
