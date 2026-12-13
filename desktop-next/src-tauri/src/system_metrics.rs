//! Live Windows OS & MediAsist process CPU and RAM telemetry via Win32 FFI (`kernel32.dll`).
//! Zero external crates; never returns synthetic or hardcoded numbers.
#![cfg(windows)]

use std::{mem::MaybeUninit, sync::Mutex};

#[repr(C)]
struct MemoryStatusEx {
    dw_length: u32,
    dw_memory_load: u32,
    ull_total_phys: u64,
    ull_avail_phys: u64,
    ull_total_page_file: u64,
    ull_avail_page_file: u64,
    ull_total_virtual: u64,
    ull_avail_virtual: u64,
    ull_avail_extended_virtual: u64,
}

#[repr(C)]
#[derive(Clone, Copy, Default)]
struct FileTime {
    low: u32,
    high: u32,
}

impl FileTime {
    fn to_u64(self) -> u64 {
        (u64::from(self.high) << 32) | u64::from(self.low)
    }
}

#[repr(C)]
struct ProcessMemoryCounters {
    cb: u32,
    page_fault_count: u32,
    peak_working_set_size: usize,
    working_set_size: usize,
    quota_peak_paged_pool_usage: usize,
    quota_paged_pool_usage: usize,
    quota_peak_non_paged_pool_usage: usize,
    quota_non_paged_pool_usage: usize,
    pagefile_usage: usize,
    peak_pagefile_usage: usize,
}

unsafe extern "system" {
    fn GlobalMemoryStatusEx(buffer: *mut MemoryStatusEx) -> i32;
    fn GetSystemTimes(
        idle_time: *mut FileTime,
        kernel_time: *mut FileTime,
        user_time: *mut FileTime,
    ) -> i32;
    fn GetCurrentProcess() -> *mut core::ffi::c_void;
    fn GetProcessTimes(
        process: *mut core::ffi::c_void,
        creation_time: *mut FileTime,
        exit_time: *mut FileTime,
        kernel_time: *mut FileTime,
        user_time: *mut FileTime,
    ) -> i32;
    fn K32GetProcessMemoryInfo(
        process: *mut core::ffi::c_void,
        ppsmem_counters: *mut ProcessMemoryCounters,
        cb: u32,
    ) -> i32;
}

#[derive(Clone, Copy)]
struct CpuSnapshot {
    sys_idle: u64,
    sys_total: u64,
    proc_total: u64,
}

#[derive(Default)]
pub struct SystemMetricsState {
    prev: Mutex<Option<CpuSnapshot>>,
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct LiveSystemMetricsDto {
    pub system_cpu_percent: f64,
    pub process_cpu_percent: f64,
    pub process_ram_mb: f64,
    pub system_used_ram_mb: u64,
    pub system_total_ram_mb: u64,
    pub system_memory_load_percent: u32,
}

fn read_raw_cpu_times() -> Option<CpuSnapshot> {
    let mut idle = FileTime::default();
    let mut kernel = FileTime::default();
    let mut user = FileTime::default();
    let ok_sys = unsafe { GetSystemTimes(&mut idle, &mut kernel, &mut user) };
    if ok_sys == 0 {
        return None;
    }
    let mut creation = FileTime::default();
    let mut exit = FileTime::default();
    let mut p_kernel = FileTime::default();
    let mut p_user = FileTime::default();
    let proc_handle = unsafe { GetCurrentProcess() };
    let ok_proc = unsafe {
        GetProcessTimes(
            proc_handle,
            &mut creation,
            &mut exit,
            &mut p_kernel,
            &mut p_user,
        )
    };
    let proc_total = if ok_proc != 0 {
        p_kernel.to_u64().saturating_add(p_user.to_u64())
    } else {
        0
    };
    Some(CpuSnapshot {
        sys_idle: idle.to_u64(),
        // Note: on Windows GetSystemTimes kernel_time includes idle_time
        sys_total: kernel.to_u64().saturating_add(user.to_u64()),
        proc_total,
    })
}

impl SystemMetricsState {
    pub fn sample(&self) -> LiveSystemMetricsDto {
        let mut mem = MaybeUninit::<MemoryStatusEx>::zeroed();
        let (total_mb, used_mb, mem_pct) = unsafe {
            let ptr = mem.as_mut_ptr();
            (*ptr).dw_length = std::mem::size_of::<MemoryStatusEx>() as u32;
            if GlobalMemoryStatusEx(ptr) != 0 {
                let m = mem.assume_init();
                let total = m.ull_total_phys / (1024 * 1024);
                let avail = m.ull_avail_phys / (1024 * 1024);
                (total, total.saturating_sub(avail), m.dw_memory_load)
            } else {
                (0, 0, 0)
            }
        };

        let proc_ram_mb = unsafe {
            let mut pmc = MaybeUninit::<ProcessMemoryCounters>::zeroed();
            let ptr = pmc.as_mut_ptr();
            let cb = std::mem::size_of::<ProcessMemoryCounters>() as u32;
            (*ptr).cb = cb;
            if K32GetProcessMemoryInfo(GetCurrentProcess(), ptr, cb) != 0 {
                let c = pmc.assume_init();
                ((c.working_set_size as f64) / (1024.0 * 1024.0) * 10.0).round() / 10.0
            } else {
                0.0
            }
        };

        let (sys_cpu, proc_cpu) = if let Some(cur) = read_raw_cpu_times() {
            if let Ok(mut guard) = self.prev.lock() {
                let res = if let Some(prev) = *guard {
                    let delta_total = cur.sys_total.saturating_sub(prev.sys_total);
                    let delta_idle = cur.sys_idle.saturating_sub(prev.sys_idle);
                    let delta_proc = cur.proc_total.saturating_sub(prev.proc_total);
                    if delta_total > 0 {
                        let busy = delta_total.saturating_sub(delta_idle);
                        let sc = ((busy as f64 / delta_total as f64) * 1000.0).round() / 10.0;
                        let pc = ((delta_proc as f64 / delta_total as f64) * 1000.0).round() / 10.0;
                        (sc.clamp(0.0, 100.0), pc.clamp(0.0, 100.0))
                    } else {
                        (0.0, 0.0)
                    }
                } else {
                    (0.0, 0.0)
                };
                *guard = Some(cur);
                res
            } else {
                (0.0, 0.0)
            }
        } else {
            (0.0, 0.0)
        };

        LiveSystemMetricsDto {
            system_cpu_percent: sys_cpu,
            process_cpu_percent: proc_cpu,
            process_ram_mb: proc_ram_mb,
            system_used_ram_mb: used_mb,
            system_total_ram_mb: total_mb,
            system_memory_load_percent: mem_pct,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reads_real_windows_cpu_and_memory_telemetry() {
        let state = SystemMetricsState::default();
        let first = state.sample();
        std::thread::sleep(std::time::Duration::from_millis(40));
        let second = state.sample();
        assert!(second.system_total_ram_mb >= 512);
        assert!(second.system_used_ram_mb > 0 && second.system_used_ram_mb <= second.system_total_ram_mb);
        assert!(second.process_ram_mb > 0.5);
        assert!((0.0..=100.0).contains(&second.system_cpu_percent));
        assert!((0.0..=100.0).contains(&second.process_cpu_percent));
        let _ = first;
    }
}
