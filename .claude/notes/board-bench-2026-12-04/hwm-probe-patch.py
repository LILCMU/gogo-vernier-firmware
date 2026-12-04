import sys, re
p = sys.argv[1]; s = open(p).read()
probe = '''void loop()
{
    {   // HWM probe (scratch, never committed)
        static uint32_t lastHwm = 0;
        if (millis() - lastHwm > 5000)
        {
            lastHwm = millis();
            TaskStatus_t ts[24];
            UBaseType_t n = uxTaskGetSystemState(ts, 24, NULL);
            for (UBaseType_t i = 0; i < n; i++)
                log_i("HWM %s %u", ts[i].pcTaskName, (unsigned)ts[i].usStackHighWaterMark);
        }
    }
'''
s = s.replace('void loop()\n{\n', probe, 1)
open(p, 'w').write(s)
