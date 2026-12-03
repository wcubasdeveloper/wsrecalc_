using Domain.Entities;
using Infrastructure.Options;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Infrastructure.Background
{
    public class TrackBufferMonitor
    {
        private Track? _lastTrack;
        private int _countTrackInBuffer;
        BatchOptions? _optsBuffer;
        RedisOptions? _optsRedis;

        public Track? GetLastTrack() => _lastTrack;
        public BatchOptions? GetBatchOptions() => _optsBuffer;
        public RedisOptions? GetRedisOptions() => _optsRedis;

        public void setBatchOptions(BatchOptions b)
        {
            _optsBuffer = b;
        }

        public void setLastTrack(Track t)
        {
            _lastTrack = t;
        }

        public int GetCountTrackInBuffer() => _countTrackInBuffer;
        public void setCountTrackInBuffer(int c)
        {
            _countTrackInBuffer = c;
        }
    }
}
