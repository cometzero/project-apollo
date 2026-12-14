"""Exercise Zephyr's Pdelay request transitions with late and current replies."""
from pathlib import Path
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]
ZEPHYR = ROOT / "hsoc-stack/components/system_mgmt/zephyrproject/zephyr"


@pytest.mark.parametrize("late", ["resp", "follow_up"])
def test_late_pdelay_reply_does_not_complete_new_request(tmp_path, late):
    source = (ZEPHYR / "subsys/net/l2/ethernet/gptp/gptp_md.c").read_text()
    start = source.index("case GPTP_PDELAY_REQ_SEND_REQ:")
    end = source.index("case GPTP_PDELAY_REQ_WAIT_ITV_TIMER:", start)
    # Use the actual send and receive cases. Stub out timer and packet I/O.
    harness = r"""
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
enum { GPTP_PDELAY_REQ_SEND_REQ, GPTP_PDELAY_REQ_WAIT_RESP,
       GPTP_PDELAY_REQ_WAIT_FOLLOW_UP, GPTP_PDELAY_REQ_WAIT_ITV_TIMER,
       GPTP_PDELAY_REQ_RESET };
struct exchange {
    int state, rcvd_pdelay_resp, rcvd_pdelay_follow_up;
    void *tx_pdelay_req_ptr, *rcvd_pdelay_resp_ptr, *rcvd_pdelay_follow_up_ptr;
    bool pdelay_timer_expired;
};
static int old, current, released;
#define net_pkt_unref(p) do { assert((p) == &old); released++; } while (0)
#define k_timer_stop(...)
#define k_timer_start(...)
#define gptp_send_pdelay_req(port)
#define gptp_md_pdelay_compute(port)
#define gptp_handle_pdelay_resp(port, p) (assert((p) == &current), 0)
#define gptp_handle_pdelay_follow_up(port, p) (assert((p) == &current), 0)

static void step(struct exchange *state)
{
    void *pkt;
    switch (state->state) {
""" + source[start:end] + r"""
    }
}

int main(void)
{
    /* The RX thread handles a late packet after the interval timer
     * selected SEND_REQ but before the next state-machine step. */
    struct exchange s = {.state = GPTP_PDELAY_REQ_SEND_REQ};
    s.rcvd_pdelay_LATE = 1;
    s.rcvd_pdelay_LATE_ptr = &old;
    step(&s);
    assert(released == 1);
    assert(!s.rcvd_pdelay_resp && !s.rcvd_pdelay_follow_up);
    step(&s);
    assert(s.state == GPTP_PDELAY_REQ_WAIT_RESP);
    s.rcvd_pdelay_resp_ptr = &current;
    s.rcvd_pdelay_resp++;
    step(&s);
    step(&s);
    assert(s.state == GPTP_PDELAY_REQ_WAIT_FOLLOW_UP);
    s.rcvd_pdelay_follow_up_ptr = &current;
    s.rcvd_pdelay_follow_up++;
    step(&s);
    assert(s.state == GPTP_PDELAY_REQ_WAIT_ITV_TIMER);
}
""".replace("_LATE", "_" + late)
    binary = tmp_path / "pdelay"
    subprocess.run(["cc", "-std=c11", "-Wall", "-Werror", "-x", "c", "-", "-o", binary],
                   input=harness, text=True, check=True)
    subprocess.run([binary], cwd=tmp_path, check=True)
