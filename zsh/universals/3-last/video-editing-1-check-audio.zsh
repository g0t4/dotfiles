# USAGE: video_editing_1_check_audio *.mp4
# Check 0.5–1.3 s of padding at each edge and report audio levels.
function video_editing_1_check_audio() {

  if [ "${#@}" -eq 0 ]; then
    echo "no files specified, using *.mp4 in current dir"
    search_in=(*.mp4)
  else
    search_in=("${@[@]}")
  fi

  local min_padding=0.5 max_padding=1.3
  local first_silence_start start_silence_detects start_silence_ends _ends_at
  local silence_remove="silenceremove=start_periods=1:start_threshold=-40dB:stop_periods=-1:stop_threshold=-40dB:detection=rms"

  for clip in ${search_in}; do

    log_blue "\n## ${clip:t} "

    # A pause after speech can be the first silence long enough for FFmpeg
    # to report. Only count it as opening padding if it starts at time zero.
    start_silence_detects=$( ffmpeg -hide_banner -nostats -t 2 -i "$clip" -vn \
      -af "silencedetect=d=$min_padding" \
      -f null /dev/null 2>&1 )
    first_silence_start=$(awk '/silence_start:/ {print $NF; exit}' <<< "$start_silence_detects")
    start_silence_ends=$(awk '/silence_end:/ {sub(/^.*silence_end:/, "silence_end:"); print; exit}' <<< "$start_silence_detects")
    if [[ -z "$first_silence_start" || -z "$start_silence_ends" ]]; then
      log_error "@start no silence of at least $min_padding seconds detected"
    elif (( first_silence_start != 0 )); then
      log_error "@start less than $min_padding seconds of padding (first qualifying pause starts at ${first_silence_start}s)"
    else
      _ends_at=$(cut -d' ' -f2 <<< "$start_silence_ends")
      if (( _ends_at > max_padding )); then
        log_error "@start silence greater than $max_padding seconds"
      fi
      echo "[@start] ${start_silence_ends}"
    fi

    # END SILENCE CHECK
    # look at silence in last 2 seconds... should enough to assume that duration as a check is all I need
    end_silence_detects=$( ffmpeg -hide_banner -sseof -2 -i "$clip" \
      -af "silencedetect=d=$min_padding" \
      -f null /dev/null 2>&1 )
    end_silence_duration=$( echo $end_silence_detects | grep -o "silence_end:.*" | tail -n 1 )
    _end_ends_at=$( echo $end_silence_duration | cut -d' ' -f2 )
    _end_duration=$( echo $end_silence_duration | cut -d' ' -f5 )
    if [ -z "$end_silence_duration" ]; then
      log_error "@end no silence of at least $min_padding seconds detected"
    else
      if (( $_end_duration > max_padding )); then
        log_error "@end silence greater than $max_padding seconds"
      fi
      # PRN 1.95 might not always work depending on the video but I think it will, maybe drop to 1.92 if false positive
      if (( $_end_ends_at < 1.95 )); then
        log_error "@end silence appears to stop before end of clip, is there noise at the end?"
      fi
      echo "[@end] ${end_silence_duration}"
    fi
    # ametadata https://ffmpeg.org/ffmpeg-all.html#metadata_002c-ametadata
    # ffmpeg -hide_banner -i "$clip" \
    #   -af "volumedetect,ametadata=print:key=lavfi.r128.I, file=openvino.log:overwrite=true" -f null /dev/null

      #  -af "volumedetect,ametadata=print:key=lavfi.r128.I, file=openvino.log:overwrite=true" -f null /dev/null


    ####### LEGACY VOLUME DETECT ON ENTIRE CLIP (includes silence periods)
    #
    # TODO get rid of legacy if I find that the new volumedetect w/ silence_remove is close enough
    #  my heuristics about level are rooted in the level I check w/ silences included... and assumes that silences are relatively consistent (expected silence ratio in speaking from natural pauses)... so I suspect it is safe to remove them and keep my heurisitc of 20-23dB being a good mean level)
    #  maybe adjust to -19 to -23 dB as acceptable? I noticed about 1dB gap legacy vs silence_remove... from samples of me speaking with natural pauses... so far that's the gap
    #
    # FYI add -t 10 to take first 10 seconds only, add before -i option
    echo
    echo "LEGACY volumedetect (includes silences which largely affects mean and number of samples)"
    _parsed=$(ffmpeg -hide_banner -i "$clip" \
      -af volumedetect -f null /dev/null 2>&1 | grep -v 'n_samples: 0' | grep Parsed)
    _max_volume=$(echo $_parsed | grep -o "max_volume:.*" | cut -d' ' -f2)
    _mean_volume=$(echo $_parsed | grep -o "mean_volume:.*" | cut -d' ' -f2)
    _n_samples=$(echo $_parsed | grep -o "n_samples:.*" | cut -d' ' -f2)
    echo "volume: MEAN: $_mean_volume, MAX: $_max_volume, n_samples: $_n_samples"
    _histogram=$(echo $_parsed | grep -o "histogram.*")
    # IIUC no reason why max_volume wouldn't be <= max of histogram too?
    # max is expressed as a negative number so -3.0 is 3dB ... so if max is > -3.0 then it is too loud (at least)
    # most clips should be 4/5/6 as topmost level (a few samples at 3dB is fine too), > 10@3dB is maybe an indicator that smth is too loud?
    if (( $_max_volume > -3.0 )); then
      log_error "max volume < 3dB"
    fi
    echo $_histogram # for now print for all clips (red of errors stands out)

    ####### VOLUME DETECT ON ENTIRE CLIP
    echo
    echo "NEW volumedetect w/o silences"
    # FYI add -t 10 to take first 10 seconds only, add before -i option
    _parsed=$(ffmpeg -hide_banner -i "$clip" \
      -af "${silence_remove},volumedetect" -f null /dev/null 2>&1 | grep -v 'n_samples: 0' | grep Parsed)
    # FYI grep -v 'n_samples: 0' | is to skip first initialization report of n_samples... only want the actual value at end (non-zero)
    _max_volume=$(echo $_parsed | grep -o "max_volume:.*" | cut -d' ' -f2)
    _mean_volume=$(echo $_parsed | grep -o "mean_volume:.*" | cut -d' ' -f2)
    _n_samples=$(echo $_parsed | grep -o "n_samples:.*" | cut -d' ' -f2)
    echo "volume: MEAN: $_mean_volume, MAX: $_max_volume, n_samples: $_n_samples"
    _histogram=$(echo $_parsed | grep -o "histogram.*")
    # IIUC no reason why max_volume wouldn't be <= max of histogram too?
    # max is expressed as a negative number so -3.0 is 3dB ... so if max is > -3.0 then it is too loud (at least)
    # most clips should be 4/5/6 as topmost level (a few samples at 3dB is fine too), > 10@3dB is maybe an indicator that smth is too loud?
    if (( $_max_volume > -3.0 )); then
      log_error "max volume < 3dB"
    fi
    echo $_histogram # for now print for all clips (red of errors stands out)


    echo
    function show_geometric_mean_of_peak() {
        local window_ms=$1
        local audio_sample_rate=48000
        local samples_per_window=$((audio_sample_rate * window_ms / 1000))

        ffmpeg -hide_banner -nostats -i "$clip" \
          -af "${silence_remove},aresample=${audio_sample_rate},asetnsamples=n=${samples_per_window}:p=0,astats=metadata=1:reset=1:measure_perchannel=none:measure_overall=Peak_level,ametadata=mode=print:key=lavfi.astats.Overall.Peak_level" \
          -f null /dev/null 2>&1 |
          awk -F= -v window_ms="$window_ms" '
            /lavfi.astats.Overall.Peak_level=/ {
              peak = $NF + 0
              if ($NF != "-inf" && peak > -50) {
                sum += peak
                count++
              }
            }
            END {
              if (count)
                printf "Mean %dms peak: %.2f dBFS (%d windows)\n", window_ms, sum/count, count
              else
                printf "Mean %dms peak: no active audio detected\n", window_ms
            }'
    }

    show_geometric_mean_of_peak 2000
    show_geometric_mean_of_peak 100
    echo
    echo

    # ??? todo ebur128 loudness filter!
    #  learn: https://tech.ebu.ch/loudness
    # cool way to understand this: video output that shows levels!
    #   ffplay -f lavfi -i "amovie=m02c30.mp4,ebur128=video=1:meter=18 [out0][out1]"

  done

}
