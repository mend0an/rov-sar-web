@echo off
REM ===========================================================================
REM  config.bat: HANYA nama conda environment.
REM
REM  Semua pengaturan lain (model, video, ROV, GPS, port, ...) sekarang ada di
REM  rov_sar.conf. Nama conda env tetap di sini karena harus diketahui
REM  sebelum Python bisa dijalankan untuk membaca rov_sar.conf.
REM ===========================================================================

set CONDA_ENV=yolo_sar
