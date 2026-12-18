// Preloaded into the vision server (LD_PRELOAD) to cap FFmpeg decoder threads.
//
// OpenCV 4.6's FFmpeg backend sizes every decoder's thread pool with
// sysconf(_SC_NPROCESSORS_ONLN) and offers no way to change it (CAP_PROP_N_THREADS
// arrived later). With 36 looping videos on a 16-core host that is ~580 decoder
// threads whose frame-threading buffers held about 2.6 GB. One decoder thread per
// video keeps the same frames and FPS at about 1.2 GB for the whole process.
//
// Only calls made from libopencv_videoio get VISION_DECODER_THREADS; every other
// caller (OpenCV's parallel_for, the NPU runtime) still sees the real CPU count.
#include <dlfcn.h>
#include <unistd.h>

#include <cstdlib>
#include <cstring>

extern "C" long sysconf(int name) {
    using Sysconf = long (*)(int);
    static const Sysconf real_sysconf = reinterpret_cast<Sysconf>(dlsym(RTLD_NEXT, "sysconf"));
    if (name == _SC_NPROCESSORS_ONLN) {
        static const long limit = [] {
            const char* value = std::getenv("VISION_DECODER_THREADS");
            return value ? std::atol(value) : 0L;
        }();
        Dl_info caller;
        if (limit > 0 && dladdr(__builtin_return_address(0), &caller) && caller.dli_fname &&
            std::strstr(caller.dli_fname, "libopencv_videoio")) {
            return limit;
        }
    }
    return real_sysconf(name);
}
