#include <unity.h>
#include "../../src/config/config.h"

// Custom PCB: no button may sit on a pin the S3 reserves.
void test_button_gpio_pcb_safe_pins()
{
    for (int i = 0; i < numHardwareButtons; i++)
    {
        int gpio = BOARD_BUTTON_PINS[i];
        TEST_ASSERT_TRUE_MESSAGE(gpio >= 1 && gpio <= 48, "Button GPIO out of S3 range");
        TEST_ASSERT_FALSE_MESSAGE(gpio == 19 || gpio == 20, "GPIO 19/20 are USB on the S3");
        TEST_ASSERT_FALSE_MESSAGE(gpio >= 26 && gpio <= 37, "GPIO 26-37 are flash/PSRAM on the S3");
        TEST_ASSERT_FALSE_MESSAGE(gpio == 3 || gpio == 45 || gpio == 46, "GPIO 3/45/46 are strapping pins");
        for (int j = i + 1; j < numHardwareButtons; j++)
        {
            TEST_ASSERT_NOT_EQUAL_MESSAGE(gpio, BOARD_BUTTON_PINS[j], "Two buttons share a GPIO");
        }
    }
}

void test_button_configuration_consistency()
{
    // Test that button actions are properly configured
    for (int i = 0; i < numHardwareButtons; i++)
    {
        TEST_ASSERT_NOT_NULL_MESSAGE(defaultButtonActions[i].shortAction, "Button short action should not be null");
        TEST_ASSERT_TRUE_MESSAGE(strlen(defaultButtonActions[i].shortAction) > 0, "Button short action should not be empty");
        
        // All buttons should have LED effects configured
        TEST_ASSERT_NOT_NULL_MESSAGE(defaultButtonActions[i].shortLedEffect, "Button LED effect should not be null");
        TEST_ASSERT_TRUE_MESSAGE(strlen(defaultButtonActions[i].shortLedEffect) > 0, "Button LED effect should not be empty");
    }
}

void run_button_gpio_safety_tests()
{
    RUN_TEST(test_button_gpio_pcb_safe_pins);
    RUN_TEST(test_button_configuration_consistency);
}
