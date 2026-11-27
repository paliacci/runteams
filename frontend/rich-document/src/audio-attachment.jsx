import React, {useRef, useState} from 'react';
import {Download, Pause, Play} from 'lucide-react';
import {useCopy} from './editor-locale.js';

export function isMp3(mime, name) {
  const type = (mime || '').split(';')[0].trim().toLowerCase();
  return ['audio/mpeg', 'audio/mp3', 'audio/x-mp3'].includes(type) || /\.mp3$/i.test(name || '');
}

function timeLabel(seconds) {
  const whole = Math.floor(seconds);
  const minutes = Math.floor(whole / 60);
  const rest = String(whole % 60).padStart(2, '0');
  return minutes < 60 ? `${minutes}:${rest}` : `${Math.floor(minutes / 60)}:${String(minutes % 60).padStart(2, '0')}:${rest}`;
}

export function AudioAttachment({name, url, download}) {
  const copy = useCopy();
  const player = useRef(null);
  const [playing, setPlaying] = useState(false);
  const [duration, setDuration] = useState(0);
  const [position, setPosition] = useState(0);
  const [failed, setFailed] = useState(false);
  const playLabel = playing ? copy('暂停', 'Pause') : copy('播放', 'Play');
  const downloadLabel = copy('下载', 'Download');
  const elapsed = timeLabel(position);
  const total = duration ? timeLabel(duration) : '–:––';

  async function togglePlayback() {
    const audio = player.current;
    if (!audio.paused) return audio.pause();
    try {
      await audio.play();
    } catch (error) {
      if (error.name !== 'AbortError') setFailed(true);
    }
  }

  function startPlayback(event) {
    const audio = event.currentTarget;
    for (const other of audio.ownerDocument.querySelectorAll('.rt-audio audio')) {
      if (other !== audio && !other.paused) other.pause();
    }
    setPlaying(true);
  }

  return <div className="rt-audio">
    <audio ref={player} src={url} preload="metadata"
      onPlay={startPlayback} onPause={() => setPlaying(false)} onEnded={() => setPlaying(false)}
      onDurationChange={event => {
        const seconds = event.currentTarget.duration;
        setDuration(Number.isFinite(seconds) ? seconds : 0);
      }}
      onTimeUpdate={event => setPosition(event.currentTarget.currentTime)}
      onError={() => setFailed(true)} />
    <button type="button" className="rt-audio-play" disabled={failed} onClick={togglePlayback}
      aria-label={`${playLabel} ${name}`} title={playLabel}>
      {playing ? <Pause size={16} fill="currentColor"/> : <Play size={16} fill="currentColor"/>}
    </button>
    <div className="rt-audio-content">
      <div className="rt-audio-title" title={name}>{name}</div>
      {failed ? <span className="rt-audio-status" role="status">{copy('无法试听，可下载音频。', 'Preview unavailable. Download the audio to listen.')}</span> :
        <div className="rt-audio-timeline">
          <input type="range" min="0" max={duration || 0} step="any" value={Math.min(position, duration)}
            disabled={!duration} aria-label={`${copy('播放进度', 'Playback position')} ${name}`}
            aria-valuetext={`${elapsed} / ${total}`}
            onChange={event => {
              const seconds = Number(event.target.value);
              player.current.currentTime = seconds;
              setPosition(seconds);
            }}
            onKeyDown={event => {
              if (!['ArrowLeft', 'ArrowRight'].includes(event.key)) return;
              event.preventDefault();
              event.stopPropagation();
              const seconds = Math.min(duration, Math.max(0, player.current.currentTime + (event.key === 'ArrowRight' ? 1 : -1)));
              player.current.currentTime = seconds;
              setPosition(seconds);
            }} />
          <span className="rt-audio-time">{elapsed} / {total}</span>
        </div>}
    </div>
    <button type="button" className="rt-audio-download" onClick={download}
      aria-label={`${downloadLabel} ${name}`} title={downloadLabel}><Download size={16}/></button>
  </div>;
}
