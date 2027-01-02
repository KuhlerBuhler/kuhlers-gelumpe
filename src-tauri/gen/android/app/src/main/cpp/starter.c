/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Runs the emulator service (tools/emu/server.py) in the embedded Python, on the calling thread: that thread becomes Python's
 * main thread, the only one that may set signal handlers. tools/emu/build-android.mjs builds it as libgelumpe_starter.so. */
#include <Python.h>
#include <fcntl.h>
#include <jni.h>
#include <unistd.h>

JNIEXPORT jint JNICALL Java_de_kbproductions_gelumpe_EmulatorService_run(JNIEnv *env, jobject self, jstring home, jstring script, jstring port, jstring log) {
    (void)self;
    const char *h = (*env)->GetStringUTFChars(env, home, NULL), *s = (*env)->GetStringUTFChars(env, script, NULL);
    const char *p = (*env)->GetStringUTFChars(env, port, NULL), *l = (*env)->GetStringUTFChars(env, log, NULL);
    int out = open(l, O_WRONLY | O_CREAT | O_TRUNC | O_APPEND, 0600);
    if (out >= 0) {
        dup2(out, 1);
        dup2(out, 2);
        close(out);
    }
    char *argv[] = {(char *)s, "--port", (char *)p};
    PyConfig config;
    PyConfig_InitPythonConfig(&config);
    config.parse_argv = 0;
    PyStatus status = PyConfig_SetBytesString(&config, &config.home, h);
    if (!PyStatus_Exception(status)) status = PyConfig_SetBytesString(&config, &config.run_filename, s);
    if (!PyStatus_Exception(status)) status = PyConfig_SetBytesArgv(&config, 3, argv);
    if (!PyStatus_Exception(status)) status = Py_InitializeFromConfig(&config);
    PyConfig_Clear(&config);
    if (PyStatus_Exception(status)) {
        dprintf(2, "Python: %s\n", status.err_msg ? status.err_msg : "?");
        return -1;
    }
    return Py_RunMain();
}
