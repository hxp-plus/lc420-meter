// lc420_temp.cpp — tiny C-ABI wrapper around the AMD Ryzen Master SDK.
//
// Exports:
//   int  lc420_temp_open(void);        // 0 = OK, negative = error code
//   int  lc420_temp_get(double *tC);   // 0 = OK on success, writes Celsius
//   void lc420_temp_close(void);
//
// Requires admin (AMDRyzenMasterDriverV29 blocks non-elevated clients).
// On Zen5 (family 1Ah) GetCurrentTemperature is deprecated -> use GetPMTableData.

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <cstdio>
#include <cfloat>

#include "IPlatform.h"
#include "IDeviceManager.h"
#include "ICPUEx.h"
#include "IDevice.h"

static IPlatform* g_plat = nullptr;
static ICPUEx* g_cpu = nullptr;
static bool g_inited = false;

extern "C" {

__declspec(dllexport) int lc420_temp_open(void) {
    if (g_inited) return 0;
    try {
        g_plat = &GetPlatform();
        if (!g_plat->Init()) return -1;
        IDeviceManager& dm = g_plat->GetIDeviceManager();
        g_cpu = (ICPUEx*)dm.GetDevice(dtCPU, 0);
        if (!g_cpu) return -2;
        g_inited = true;
        return 0;
    } catch (...) {
        return -3;
    }
}

__declspec(dllexport) int lc420_temp_get(double *tC) {
    if (!g_inited && lc420_temp_open() != 0) return -1;
    try {
        PMTable pm{};
        int rc = g_cpu->GetPMTableData(pm);
        if (rc == 0 && pm.dTemperature > 0 && pm.dTemperature < 1000) {
            *tC = pm.dTemperature;
            return 0;
        }
        // Fallbacks in case PMTable temperature is not filled on this RM version.
        double t = 0;
        rc = g_cpu->GetCurrentTemperature(t);
        if (rc == 0 && t > 0) { *tC = t; return 0; }

        CPUParameters p{};
        rc = g_cpu->GetCPUParameters(p);
        if (rc == 0 && p.dTemperature > 0) { *tC = p.dTemperature; return 0; }

        float cHTC = 0;
        rc = g_cpu->GetPowerMonitorDetails(pm.stPMData);
        if (rc == 0) {
            cHTC = pm.stPMData.stPowerMonitorData.fcHTCValue;
            if (cHTC > 0) { *tC = cHTC; return 0; }
        }
        return -2;
    } catch (...) {
        return -3;
    }
}

__declspec(dllexport) void lc420_temp_close(void) {
    if (g_plat) { try { g_plat->UnInit(); } catch (...) {} }
    g_inited = false;
    g_cpu = nullptr;
    g_plat = nullptr;
}

} // extern "C"
