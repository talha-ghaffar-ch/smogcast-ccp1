// smoke_test.cu -- SmogCast (CCP-1) home-PC CUDA check, Phase 2 set-up only.
// CC425 Parallel and Distributed Computing, Fall 2026.
//
// Target: NVIDIA GeForce RTX 5060 Ti 16 GB (Blackwell GB206, compute
// capability 12.0, sm_120), native Windows, MSVC host compiler. Written on a
// laptop without an NVIDIA GPU, so it has not been compiled yet; the first
// compile happens on the home PC (cuda/build.ps1 or cuda/CMakeLists.txt).
//
// This is not SmogCast code: there is no stencil and no solver here. It checks
// that the toolchain and the card work, and it measures the GPU numbers that
// the Phase 1 report could only assume:
//   1. device properties: name, compute capability, SMs, memory, L2 cache,
//      memory bus and clocks (read with cudaDeviceGetAttribute, because
//      CUDA 13 removed clockRate and memoryClockRate from cudaDeviceProp)
//   2. compute capability 12.0 or higher (a warning otherwise)
//   3. a double-precision vector add c[i] = a[i] + b[i] on 16M elements,
//      compared bit for bit with the CPU (one IEEE addition rounds the same
//      way on both, so any difference is a real error)
//   4. a triad a[i] = b[i] + s * c[i] in doubles, the probe of tools/bwbench.c,
//      on arrays the size of each tier, timed with CUDA events, best of 5,
//      in GB/s for 24 B and 32 B per element ("about 85% of 448 GB/s")
//   5. the cost of one kernel launch ("about 4 us per launch")
//   6. pinned host <-> device copy speed (PCIe 5.0 x8 peak: 31.5 GB/s)
//
// Usage:   gpu_smoke [results_file]
//   Everything is printed; with results_file the same text is also written
//   to that file (cuda/build.ps1 -Run uses results/gpu/smoke_<computer>.txt).
// Exit code: 0 all checks passed, 1 a result was wrong, 2 CUDA error or no GPU.
// Build:   nvcc -O3 -arch=sm_120 -std=c++17 -o gpu_smoke.exe smoke_test.cu
#include <cuda_runtime.h>

#include <chrono>
#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <vector>

// ---- output: to the console, and to the results file if one was given ------
static FILE* g_log = nullptr;

static void vsay(FILE* to, const char* fmt, va_list ap) {
    if (g_log) {
        va_list copy;
        va_copy(copy, ap);
        std::vfprintf(g_log, fmt, copy);
        va_end(copy);
        std::fflush(g_log);
    }
    std::vfprintf(to, fmt, ap);
    std::fflush(to);
}
static void say(const char* fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    vsay(stdout, fmt, ap);
    va_end(ap);
}
static void say_err(const char* fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    vsay(stderr, fmt, ap);
    va_end(ap);
}

static FILE* open_for_writing(const char* path) {
#ifdef _MSC_VER
    FILE* f = nullptr;                          // MSVC warns about plain fopen
    return fopen_s(&f, path, "w") == 0 ? f : nullptr;
#else
    return std::fopen(path, "w");
#endif
}

static void explain_error(cudaError_t e) {
    if (e == cudaErrorNoKernelImageForDevice)
        say_err("  hint: this program holds sm_120 code only. Build it for your GPU with\n"
                "        cuda\\build.ps1 -Arch sm_XY, or run it on the RTX 5060 Ti.\n");
    else if (e == cudaErrorInsufficientDriver)
        say_err("  hint: the NVIDIA driver is older than this CUDA runtime. Install the newest\n"
                "        driver from https://www.nvidia.com/Download/index.aspx\n");
    else if (e == cudaErrorNoDevice)
        say_err("  hint: no CUDA GPU found. Is the NVIDIA driver installed (try nvidia-smi)?\n");
    else if (e == cudaErrorMemoryAllocation)
        say_err("  hint: not enough free GPU memory. Close other programs that use the GPU.\n");
}

// Every CUDA call goes through this: print what failed and where, then exit 2.
#define CUDA_CHECK(call)                                                      \
    do {                                                                      \
        const cudaError_t err_ = (call);                                      \
        if (err_ != cudaSuccess) {                                            \
            say_err("CUDA error %s (%d): %s\n  at %s:%d in: %s\n",            \
                    cudaGetErrorName(err_), (int)err_,                        \
                    cudaGetErrorString(err_), __FILE__, __LINE__, #call);     \
            explain_error(err_);                                              \
            std::exit(2);                                                     \
        }                                                                     \
    } while (0)

// One device attribute, or -1 if this driver does not report it.
static int attr(cudaDeviceAttr what, int dev) {
    int v = -1;
    if (cudaDeviceGetAttribute(&v, what, dev) != cudaSuccess) {
        (void)cudaGetLastError();               // clear it: "unknown" is not fatal
        return -1;
    }
    return v;
}

// Enough blocks of `threads` to cover n elements (grid-stride loops do the rest).
static unsigned int blocks_for(size_t n, unsigned int threads) {
    size_t b = (n + threads - 1) / threads;
    const size_t cap = (size_t)1 << 30;
    if (b > cap) b = cap;
    if (b == 0) b = 1;
    return (unsigned int)b;
}

// ---- kernels -----------------------------------------------------------------
__global__ void vec_add(const double* __restrict__ a, const double* __restrict__ b,
                        double* __restrict__ c, size_t n) {
    const size_t stride = (size_t)gridDim.x * blockDim.x;
    for (size_t i = (size_t)blockIdx.x * blockDim.x + threadIdx.x; i < n; i += stride)
        c[i] = a[i] + b[i];
}

// Same memory pattern as one stencil step: two arrays read, one written.
__global__ void triad(double* __restrict__ a, const double* __restrict__ b,
                      const double* __restrict__ c, double s, size_t n) {
    const size_t stride = (size_t)gridDim.x * blockDim.x;
    for (size_t i = (size_t)blockIdx.x * blockDim.x + threadIdx.x; i < n; i += stride)
        a[i] = b[i] + s * c[i];
}

__global__ void fill(double* __restrict__ x, double v, size_t n) {
    const size_t stride = (size_t)gridDim.x * blockDim.x;
    for (size_t i = (size_t)blockIdx.x * blockDim.x + threadIdx.x; i < n; i += stride)
        x[i] = v;
}

// Adds to *bad the number of elements of x that are not exactly v.
__global__ void count_not_equal(const double* __restrict__ x, double v, size_t n,
                                unsigned long long* bad) {
    const size_t stride = (size_t)gridDim.x * blockDim.x;
    unsigned long long mine = 0;
    for (size_t i = (size_t)blockIdx.x * blockDim.x + threadIdx.x; i < n; i += stride)
        if (x[i] != v) ++mine;
    if (mine != 0) atomicAdd(bad, mine);
}

__global__ void empty_kernel() {}

// ---- the checks --------------------------------------------------------------
int main(int argc, char** argv) {
    if (argc > 2 || (argc == 2 && (std::strcmp(argv[1], "-h") == 0 ||
                                   std::strcmp(argv[1], "--help") == 0))) {
        std::printf("usage: gpu_smoke [results_file]\n");
        return 2;
    }
    if (argc == 2) {
        g_log = open_for_writing(argv[1]);
        if (!g_log) {
            std::fprintf(stderr, "cannot write %s\n", argv[1]);
            return 2;
        }
    }
    int failures = 0, warnings = 0;

    char stamp[64] = "unknown time";
    const std::time_t now = std::time(nullptr);
    std::tm local_tm;
#ifdef _WIN32
    if (localtime_s(&local_tm, &now) == 0)
#else
    if (localtime_r(&now, &local_tm) != nullptr)
#endif
        std::strftime(stamp, sizeof stamp, "%Y-%m-%d %H:%M:%S", &local_tm);
    say("SmogCast GPU smoke test (target: GeForce RTX 5060 Ti 16 GB, sm_120), %s\n", stamp);

    int runtime = 0, driver = 0;
    CUDA_CHECK(cudaRuntimeGetVersion(&runtime));
    (void)cudaDriverGetVersion(&driver);          // 0 when no driver is installed
    say("CUDA runtime %d.%d; the installed driver supports CUDA up to %d.%d\n",
        runtime / 1000, (runtime % 1000) / 10, driver / 1000, (driver % 1000) / 10);
    if (driver == 0) {
        say_err("FAIL no NVIDIA driver found\n");
        explain_error(cudaErrorNoDevice);
        return 2;
    }
    if (driver < runtime) {
        say("WARN the driver is older than this CUDA runtime; update it if anything below fails\n");
        ++warnings;
    }

    int count = 0;
    const cudaError_t count_err = cudaGetDeviceCount(&count);
    if (count_err != cudaSuccess || count == 0) {
        say_err("FAIL no CUDA device: %s\n",
                count_err != cudaSuccess ? cudaGetErrorString(count_err) : "the device count is 0");
        explain_error(count_err != cudaSuccess ? count_err : cudaErrorNoDevice);
        return 2;
    }

    // ---- 1. device properties ---------------------------------------------------
    const int dev = 0;
    CUDA_CHECK(cudaSetDevice(dev));
    cudaDeviceProp prop;
    CUDA_CHECK(cudaGetDeviceProperties(&prop, dev));
    const int cc_major   = attr(cudaDevAttrComputeCapabilityMajor, dev);
    const int cc_minor   = attr(cudaDevAttrComputeCapabilityMinor, dev);
    const int sms        = attr(cudaDevAttrMultiProcessorCount, dev);
    const int thr_sm     = attr(cudaDevAttrMaxThreadsPerMultiProcessor, dev);
    const int smem_sm    = attr(cudaDevAttrMaxSharedMemoryPerMultiprocessor, dev);
    const int clk_khz    = attr(cudaDevAttrClockRate, dev);
    const int memclk_khz = attr(cudaDevAttrMemoryClockRate, dev);
    const int bus_bits   = attr(cudaDevAttrGlobalMemoryBusWidth, dev);
    const int l2_bytes   = attr(cudaDevAttrL2CacheSize, dev);
    const int fp_ratio   = attr(cudaDevAttrSingleToDoublePrecisionPerfRatio, dev);
    const int timeout    = attr(cudaDevAttrKernelExecTimeout, dev);
    const int tcc        = attr(cudaDevAttrTccDriver, dev);
    const int pci_domain = attr(cudaDevAttrPciDomainId, dev);
    const int pci_bus    = attr(cudaDevAttrPciBusId, dev);
    const int pci_device = attr(cudaDevAttrPciDeviceId, dev);
    size_t free_b = 0, total_b = 0;
    CUDA_CHECK(cudaMemGetInfo(&free_b, &total_b));

    say("\n== 1. Device %d of %d\n", dev, count);
    say("name                 %s\n", prop.name);
    say("compute capability   %d.%d\n", cc_major, cc_minor);
    say("SMs                  %d (at most %d threads and %d KB shared memory per SM)\n",
        sms, thr_sm, smem_sm >= 0 ? smem_sm / 1024 : -1);
    say("global memory        %.2f GB total (%.0f MiB), %.2f GB free now\n",
        total_b / 1e9, total_b / 1048576.0, free_b / 1e9);
    say("L2 cache             %.1f MiB (%d bytes; spec 32 MB)\n", l2_bytes / 1048576.0, l2_bytes);
    say("memory bus           %d bit, memory clock %d MHz", bus_bits, memclk_khz / 1000);
    if (bus_bits > 0 && memclk_khz > 0)
        say(" -> 2 x clock x bus / 8 = %.0f GB/s\n"
            "                     (spec 448 GB/s; GDDR7 may report its clock another way)",
            2.0 * memclk_khz * 1e3 * bus_bits / 8.0 / 1e9);
    say("\n");
    say("GPU clock            %d MHz (rated boost 2572 MHz)\n", clk_khz / 1000);
    say("FP32 : FP64 rate     %d : 1 (64 : 1 expected on GeForce Blackwell)\n", fp_ratio);
    say("kernel time limit    %s\n",
        timeout == 1 ? "yes: the card drives a display; Windows resets it if one kernel runs over about 2 s"
        : timeout == 0 ? "no" : "unknown");
    say("driver model         %s\n",
        tcc == 1 ? "TCC" : tcc == 0 ? "WDDM (normal for a GeForce card on Windows)" : "unknown");
    if (pci_bus >= 0)
        say("PCI location         %04x:%02x:%02x\n", pci_domain < 0 ? 0 : pci_domain, pci_bus,
            pci_device < 0 ? 0 : pci_device);

    // FP64 instructions per second: 128 FP32 lanes per SM on compute capability
    // 12.x (4,608 cores / 36 SMs), divided by the FP32 : FP64 ratio.
    double fp64_instr_per_s = 0.0;
    if (cc_major == 12 && sms > 0 && clk_khz > 0 && fp_ratio > 0) {
        const double fp32_lanes = 128.0;
        fp64_instr_per_s = sms * (fp32_lanes / fp_ratio) * clk_khz * 1e3;
        say("estimated peaks      FP32 %.2f TFLOP/s, FP64 %.1f GFLOP/s at the reported clock\n"
            "                     (spec: 23.7 TFLOP/s and 370.4 GFLOP/s at 2572 MHz)\n",
            sms * fp32_lanes * 2.0 * clk_khz * 1e3 / 1e12, 2.0 * fp64_instr_per_s / 1e9);
    }

    // ---- 2. compute capability --------------------------------------------------
    say("\n== 2. Compute capability\n");
    if (cc_major == 12 && cc_minor == 0) {
        say("PASS compute capability 12.0 (sm_120), as planned\n");
    } else if (cc_major == 12) {
        say("WARN compute capability 12.%d: sm_120 code runs on it, but the plan assumes 12.0\n", cc_minor);
        ++warnings;
    } else if (cc_major > 12) {
        say("WARN compute capability %d.%d is newer than 12.0: the driver compiles the\n"
            "     embedded compute_120 PTX for it at start-up; the plan assumes 12.0\n",
            cc_major, cc_minor);
        ++warnings;
    } else {
        say("WARN compute capability %d.%d is below 12.0: this program only holds sm_120\n"
            "     code, so the kernels below will fail. Build for this GPU with\n"
            "     cuda\\build.ps1 -Arch sm_%d%d\n", cc_major, cc_minor, cc_major, cc_minor);
        ++warnings;
    }

    // ---- 3. double-precision vector add, checked against the CPU ----------------
    say("\n== 3. Double-precision vector add c = a + b, checked against the CPU\n");
    {
        const size_t n = (size_t)1 << 24;              // 16,777,216 doubles, 128 MiB each
        const size_t bytes = n * sizeof(double);
        std::vector<double> ha(n), hb(n), hc(n);
        for (size_t i = 0; i < n; ++i) {
            ha[i] = 1.0 / (double)(i + 1);              // rounded values, so the sums round too
            hb[i] = 0.5 + 1.0e-3 * (double)i;
        }
        double *da = nullptr, *db = nullptr, *dc = nullptr;
        CUDA_CHECK(cudaMalloc(&da, bytes));
        CUDA_CHECK(cudaMalloc(&db, bytes));
        CUDA_CHECK(cudaMalloc(&dc, bytes));
        CUDA_CHECK(cudaMemcpy(da, ha.data(), bytes, cudaMemcpyHostToDevice));
        CUDA_CHECK(cudaMemcpy(db, hb.data(), bytes, cudaMemcpyHostToDevice));
        CUDA_CHECK(cudaMemset(dc, 0xFF, bytes));         // NaN everywhere: a skipped element fails
        vec_add<<<blocks_for(n, 256), 256>>>(da, db, dc, n);
        CUDA_CHECK(cudaGetLastError());
        CUDA_CHECK(cudaDeviceSynchronize());
        CUDA_CHECK(cudaMemcpy(hc.data(), dc, bytes, cudaMemcpyDeviceToHost));
        size_t bad = 0, first = 0;
        for (size_t i = 0; i < n; ++i) {
            const double ref = ha[i] + hb[i];
            if (std::memcmp(&hc[i], &ref, sizeof ref) != 0) {
                if (bad == 0) first = i;
                ++bad;
            }
        }
        if (bad == 0) {
            say("PASS vector add: all %llu sums identical to the CPU, bit for bit\n",
                (unsigned long long)n);
        } else {
            say("FAIL vector add: %llu of %llu sums differ; first at i = %llu (GPU %.17g, CPU %.17g)\n",
                (unsigned long long)bad, (unsigned long long)n, (unsigned long long)first,
                hc[first], ha[first] + hb[first]);
            ++failures;
        }
        CUDA_CHECK(cudaFree(da));
        CUDA_CHECK(cudaFree(db));
        CUDA_CHECK(cudaFree(dc));
    }

    // ---- 4. triad bandwidth probe (as tools/bwbench.c) -------------------------
    say("\n== 4. Triad a = b + s*c in doubles (as tools/bwbench.c), CUDA events, best of 5\n");
    cudaEvent_t e0, e1;
    CUDA_CHECK(cudaEventCreate(&e0));
    CUDA_CHECK(cudaEventCreate(&e1));
    struct Tier { const char* name; int n; };
    const Tier tiers[] = {{"S", 120}, {"M", 480}, {"L", 1200}, {"XL", 2400}, {"big", 8000}};
    double xl_ns = 0.0;
    say("# tier n elements MB_3arrays in_L2 ns_per_elem GBps_24B GBps_32B pct_of_448_24B us_per_kernel\n");
    for (const Tier& t : tiers) {
        const size_t n = (size_t)(t.n + 2) * (size_t)(t.n + 2);   // one field with its ghost ring
        const size_t bytes = n * sizeof(double);
        CUDA_CHECK(cudaMemGetInfo(&free_b, &total_b));
        if (3 * bytes + ((size_t)256 << 20) > free_b) {
            say("%s %d skipped: needs %.0f MB, only %.0f MB free\n", t.name, t.n, 3.0 * bytes / 1e6,
                free_b / 1e6);
            ++warnings;
            continue;
        }
        double *a = nullptr, *b = nullptr, *c = nullptr;
        CUDA_CHECK(cudaMalloc(&a, bytes));
        CUDA_CHECK(cudaMalloc(&b, bytes));
        CUDA_CHECK(cudaMalloc(&c, bytes));
        const unsigned int nb = blocks_for(n, 256);
        fill<<<nb, 256>>>(a, 0.0, n);
        fill<<<nb, 256>>>(b, 1.0, n);
        fill<<<nb, 256>>>(c, 2.0, n);
        CUDA_CHECK(cudaGetLastError());
        int reps = (int)(4e8 / (double)n);               // the same repeat count as bwbench.c
        if (reps < 3) reps = 3;
        triad<<<nb, 256>>>(a, b, c, 0.5, n);              // warm-up, not timed
        CUDA_CHECK(cudaGetLastError());
        CUDA_CHECK(cudaDeviceSynchronize());
        float best_ms = 1e30f;
        for (int r = 0; r < 5; ++r) {
            CUDA_CHECK(cudaEventRecord(e0));
            for (int q = 0; q < reps; ++q) triad<<<nb, 256>>>(a, b, c, 0.5, n);
            CUDA_CHECK(cudaEventRecord(e1));
            CUDA_CHECK(cudaEventSynchronize(e1));
            CUDA_CHECK(cudaGetLastError());
            float ms = 0.0f;
            CUDA_CHECK(cudaEventElapsedTime(&ms, e0, e1));
            if (ms < best_ms) best_ms = ms;
        }
        const double ns_el = 1e6 * (double)best_ms / reps / (double)n;
        const bool in_l2 = l2_bytes > 0 && 3 * bytes <= (size_t)l2_bytes;
        say("%s %d %llu %.2f %s %.4f %.1f %.1f %.0f%% %.2f\n", t.name, t.n, (unsigned long long)n,
            3.0 * bytes / 1e6, in_l2 ? "yes" : "no", ns_el, 24.0 / ns_el, 32.0 / ns_el,
            100.0 * (24.0 / ns_el) / 448.0, 1e3 * (double)best_ms / reps);

        // every a[i] must now be exactly 1 + 0.5 * 2 = 2
        unsigned long long* dbad = nullptr;
        unsigned long long hbad = 0;
        CUDA_CHECK(cudaMalloc(&dbad, sizeof *dbad));
        CUDA_CHECK(cudaMemset(dbad, 0, sizeof *dbad));
        count_not_equal<<<nb, 256>>>(a, 2.0, n, dbad);
        CUDA_CHECK(cudaGetLastError());
        CUDA_CHECK(cudaMemcpy(&hbad, dbad, sizeof hbad, cudaMemcpyDeviceToHost));
        if (hbad != 0) {
            say("FAIL triad %s: %llu of %llu results are not 1 + 0.5 * 2 = 2\n", t.name, hbad,
                (unsigned long long)n);
            ++failures;
        }
        if (std::strcmp(t.name, "XL") == 0) xl_ns = ns_el;
        CUDA_CHECK(cudaFree(dbad));
        CUDA_CHECK(cudaFree(a));
        CUDA_CHECK(cudaFree(b));
        CUDA_CHECK(cudaFree(c));
    }
    say("(S and M fit in L2 and are limited by launches, not by memory; read XL and big.)\n");
    if (xl_ns > 0.0) {
        const double g24 = 24.0 / xl_ns, g32 = 32.0 / xl_ns;
        say("XL: %.0f GB/s counting 24 B per element, %.0f%% of the 448 GB/s spec\n"
            "    (the Phase 1 estimate assumed 85%%, 381 GB/s)\n", g24, 100.0 * g24 / 448.0);
        if (g32 > 448.0)
            say("    at 32 B it would be %.0f GB/s, above the 448 GB/s peak, so the card moves\n"
                "    24 B, not 32 B, per element: writing costs no extra read here\n", g32);
        else
            say("    at 32 B it would be %.0f GB/s, so this run cannot tell 24 B from 32 B\n", g32);
        if (g24 < 100.0) {
            say("WARN the XL bandwidth is far below the spec: was the card busy or in a power-saving state?\n");
            ++warnings;
        }
        if (fp64_instr_per_s > 0.0) {
            const double t_fp64 = 12.0 / fp64_instr_per_s * 1e9;    // ns, 12 FP64 instructions
            const double t_floor = xl_ns > t_fp64 ? xl_ns : t_fp64;
            say("one SmogCast update: memory floor %.4f ns (same three streams as this triad),\n"
                "    FP64 floor %.4f ns (12 FP64 instructions); the larger gives at least\n"
                "    %.1f s per XL member (2.21e11 updates; the Phase 1 plan says 18.6 s)\n",
                xl_ns, t_fp64, 2.2118e11 * t_floor * 1e-9);
        }
    }

    // ---- 5. kernel launch cost ----------------------------------------------------
    say("\n== 5. Kernel launch cost (empty kernel)\n");
    {
        empty_kernel<<<1, 32>>>();
        CUDA_CHECK(cudaGetLastError());
        CUDA_CHECK(cudaDeviceSynchronize());
        const int queued = 20000, waited = 2000;
        const auto t0 = std::chrono::steady_clock::now();
        for (int i = 0; i < queued; ++i) empty_kernel<<<1, 32>>>();
        CUDA_CHECK(cudaGetLastError());
        CUDA_CHECK(cudaDeviceSynchronize());
        const auto t1 = std::chrono::steady_clock::now();
        for (int i = 0; i < waited; ++i) {
            empty_kernel<<<1, 32>>>();
            CUDA_CHECK(cudaDeviceSynchronize());
        }
        const auto t2 = std::chrono::steady_clock::now();
        const double us_queued = std::chrono::duration<double, std::micro>(t1 - t0).count() / queued;
        const double us_waited = std::chrono::duration<double, std::micro>(t2 - t1).count() / waited;
        say("back to back      %.2f us per launch (the Phase 1 estimate assumed about 4 us)\n", us_queued);
        say("launch and wait   %.1f us per launch (the price of synchronising after every step)\n", us_waited);
        say("    -> tier S, one member per launch: at least 1,200 x %.2f us = %.1f ms per member\n",
            us_queued, 1200.0 * us_queued / 1000.0);
    }

    // ---- 6. PCIe copies -----------------------------------------------------------
    say("\n== 6. Host <-> device copies (pinned memory, 256 MiB, best of 5)\n");
    {
        const size_t bytes = (size_t)256 << 20;
        void* h = nullptr;
        void* d = nullptr;
        CUDA_CHECK(cudaMallocHost(&h, bytes));
        CUDA_CHECK(cudaMalloc(&d, bytes));
        std::memset(h, 1, bytes);
        float best_up = 1e30f, best_down = 1e30f;
        for (int r = 0; r < 5; ++r) {
            float ms = 0.0f;
            CUDA_CHECK(cudaEventRecord(e0));
            CUDA_CHECK(cudaMemcpyAsync(d, h, bytes, cudaMemcpyHostToDevice, 0));
            CUDA_CHECK(cudaEventRecord(e1));
            CUDA_CHECK(cudaEventSynchronize(e1));
            CUDA_CHECK(cudaEventElapsedTime(&ms, e0, e1));
            if (ms < best_up) best_up = ms;
            CUDA_CHECK(cudaEventRecord(e0));
            CUDA_CHECK(cudaMemcpyAsync(h, d, bytes, cudaMemcpyDeviceToHost, 0));
            CUDA_CHECK(cudaEventRecord(e1));
            CUDA_CHECK(cudaEventSynchronize(e1));
            CUDA_CHECK(cudaEventElapsedTime(&ms, e0, e1));
            if (ms < best_down) best_down = ms;
        }
        const double up = bytes / (1e-3 * best_up) / 1e9, down = bytes / (1e-3 * best_down) / 1e9;
        say("host to device %.1f GB/s, device to host %.1f GB/s\n"
            "    (peak 31.5 GB/s at PCIe 5.0 x8, 15.8 GB/s at 4.0 x8)\n", up, down);
        say("    -> the 48 XL source fields (2.22 GB) would upload in about %.2f s\n", 2.2155e9 / (up * 1e9));
        CUDA_CHECK(cudaFreeHost(h));
        CUDA_CHECK(cudaFree(d));
    }

    CUDA_CHECK(cudaEventDestroy(e0));
    CUDA_CHECK(cudaEventDestroy(e1));
    int rc = 0;
    if (failures != 0) {
        say("\nSMOKE TEST FAILED: %d check(s) wrong, %d warning(s)\n", failures, warnings);
        rc = 1;
    } else {
        say("\nSMOKE TEST PASSED (%d warning(s))\n", warnings);
    }
    if (g_log) std::fclose(g_log);
    return rc;
}
