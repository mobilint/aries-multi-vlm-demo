if(UNIX)
    # LD_PRELOAD library that caps OpenCV's FFmpeg decoder threads; see decoder_threads.cc.
    add_library(decoder_threads SHARED decoder_threads.cc)
    target_link_libraries(decoder_threads PRIVATE ${CMAKE_DL_LIBS})
endif()
