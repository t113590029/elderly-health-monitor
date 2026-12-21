// SPDX-License-Identifier: GPL-2.0
/*
 * mqtt_synlimit - Netfilter connection rate limiter for the MQTT TLS port.
 *
 * Counts incoming TCP SYN packets (new connection attempts) to port 8883,
 * per source (IPv4 address, or IPv6 /64 prefix), in a fixed time window. When one
 * source sends more than `max_syn` SYNs inside `window_ms`, further SYNs
 * from it are dropped until the window ends, and the drop is logged to dmesg.
 *
 * Why: a flood of TLS handshakes is expensive for Mosquitto (each one costs
 * CPU for crypto). Dropping excess SYNs in the kernel stops the flood before
 * the broker ever sees it.
 *
 * Parameters (set at insmod time, readable in /sys/module/mqtt_synlimit/parameters/):
 *   port       TCP port to protect           (default 8883)
 *   max_syn    SYNs allowed per source/window (default 10)
 *   window_ms  window length in milliseconds  (default 1000)
 */
#include <linux/module.h>
#include <linux/kernel.h>
#include <linux/netfilter.h>
#include <linux/netfilter_ipv4.h>
#include <linux/netfilter_ipv6.h>
#include <linux/ip.h>
#include <linux/ipv6.h>
#include <linux/tcp.h>
#include <linux/skbuff.h>
#include <linux/jiffies.h>
#include <linux/spinlock.h>
#include <linux/jhash.h>
#include <linux/random.h>
#include <net/ipv6.h>
#include <net/net_namespace.h>

MODULE_LICENSE("GPL");
MODULE_AUTHOR("Group 4");
MODULE_DESCRIPTION("Per-source SYN rate limit for the MQTT TLS port (IPv4 + IPv6)");

static unsigned short port = 8883;
module_param(port, ushort, 0444);
MODULE_PARM_DESC(port, "TCP destination port to protect");

static unsigned int max_syn = 10;
module_param(max_syn, uint, 0444);
MODULE_PARM_DESC(max_syn, "Max SYNs per source IP per window");

static unsigned int window_ms = 1000;
module_param(window_ms, uint, 0444);
MODULE_PARM_DESC(window_ms, "Window length in ms");

/*
 * Fixed-size table keyed by source address. IPv4 addresses are stored as
 * IPv4-mapped IPv6 (::ffff:a.b.c.d) so both families share one table.
 * Memory use is constant no matter how many source addresses an attacker uses.
 *
 * Collisions: while a slot's window is active, a different source that hashes
 * to the same slot SHARES its counter instead of resetting it. Otherwise two
 * attackers in the same slot could take turns and keep resetting each other's
 * count. The cost is that an innocent source colliding with an attacker may
 * be limited too (fail closed).
 */
#define TABLE_BITS 8
#define TABLE_SIZE (1 << TABLE_BITS)

struct src_entry {
	struct in6_addr saddr;      /* last source seen in this slot */
	unsigned long window_start; /* jiffies */
	unsigned int count;
	bool active;
	bool logged;                /* already logged a drop in this window */
};

static struct src_entry table[TABLE_SIZE];
static DEFINE_SPINLOCK(table_lock);
static u32 hash_seed;

static atomic64_t total_syn = ATOMIC64_INIT(0);
static atomic64_t total_dropped = ATOMIC64_INIT(0);

static bool is_new_conn_to_port(const struct tcphdr *tcph)
{
	/* Only new connection attempts: SYN set, ACK not set. */
	return ntohs(tcph->dest) == port && tcph->syn && !tcph->ack;
}

/* Returns NF_DROP or NF_ACCEPT for a SYN to `port` from `saddr`. */
static unsigned int check_source(const struct in6_addr *saddr)
{
	struct src_entry *e;
	unsigned long now = jiffies;
	unsigned long win = msecs_to_jiffies(window_ms);
	bool drop = false, log_it = false;

	atomic64_inc(&total_syn);

	spin_lock_bh(&table_lock);
	e = &table[jhash(saddr, sizeof(*saddr), hash_seed) & (TABLE_SIZE - 1)];
	if (!e->active || time_after(now, e->window_start + win)) {
		/* empty slot, or the window expired: start a new window */
		e->active = true;
		e->window_start = now;
		e->count = 0;
		e->logged = false;
	}
	e->saddr = *saddr;
	e->count++;
	if (e->count > max_syn) {
		drop = true;
		if (!e->logged) {
			e->logged = true;
			log_it = true;
		}
	}
	spin_unlock_bh(&table_lock);

	if (!drop)
		return NF_ACCEPT;

	atomic64_inc(&total_dropped);
	/* One line per slot per window, so the flood can't flood dmesg too. */
	if (log_it) {
		if (ipv6_addr_v4mapped(saddr))
			pr_warn("mqtt_synlimit: DROP SYN from %pI4 to port %u (more than %u SYN in %u ms)\n",
				&saddr->s6_addr32[3], port, max_syn, window_ms);
		else
			pr_warn("mqtt_synlimit: DROP SYN from %pI6c/64 to port %u (more than %u SYN in %u ms)\n",
				saddr, port, max_syn, window_ms);
	}
	return NF_DROP;
}

static unsigned int synlimit_hook_v4(void *priv, struct sk_buff *skb,
				     const struct nf_hook_state *state)
{
	struct iphdr *iph;
	struct tcphdr _tcph, *tcph;
	struct in6_addr saddr;

	if (!skb)
		return NF_ACCEPT;
	iph = ip_hdr(skb);
	if (!iph || iph->protocol != IPPROTO_TCP)
		return NF_ACCEPT;
	tcph = skb_header_pointer(skb, iph->ihl * 4, sizeof(_tcph), &_tcph);
	if (!tcph || !is_new_conn_to_port(tcph))
		return NF_ACCEPT;

	ipv6_addr_set_v4mapped(iph->saddr, &saddr);
	return check_source(&saddr);
}

static unsigned int synlimit_hook_v6(void *priv, struct sk_buff *skb,
				     const struct nf_hook_state *state)
{
	struct ipv6hdr *ip6h;
	struct tcphdr _tcph, *tcph;
	struct in6_addr saddr;
	u8 nexthdr;
	__be16 frag_off;
	int offset;

	if (!skb)
		return NF_ACCEPT;
	ip6h = ipv6_hdr(skb);
	if (!ip6h)
		return NF_ACCEPT;

	/* Walk past any IPv6 extension headers to find the TCP header. */
	nexthdr = ip6h->nexthdr;
	offset = ipv6_skip_exthdr(skb, sizeof(*ip6h), &nexthdr, &frag_off);
	if (offset < 0 || nexthdr != IPPROTO_TCP)
		return NF_ACCEPT;
	if (ntohs(frag_off) & ~0x7)
		return NF_ACCEPT; /* non-first fragment: no TCP header here */

	tcph = skb_header_pointer(skb, offset, sizeof(_tcph), &_tcph);
	if (!tcph || !is_new_conn_to_port(tcph))
		return NF_ACCEPT;

	/*
	 * Key IPv6 by its /64 prefix. One host normally owns a whole /64, so
	 * keying by the full address would let an attacker use a new source
	 * address for every SYN and get a fresh max_syn allowance each time.
	 */
	saddr = ip6h->saddr;
	saddr.s6_addr32[2] = 0;
	saddr.s6_addr32[3] = 0;
	return check_source(&saddr);
}

static struct nf_hook_ops synlimit_ops[] = {
	{
		.hook     = synlimit_hook_v4,
		.pf       = NFPROTO_IPV4,
		.hooknum  = NF_INET_LOCAL_IN,   /* packets addressed to this machine */
		.priority = NF_IP_PRI_FIRST,
	},
	{
		.hook     = synlimit_hook_v6,
		.pf       = NFPROTO_IPV6,
		.hooknum  = NF_INET_LOCAL_IN,
		.priority = NF_IP6_PRI_FIRST,
	},
};

static int __init synlimit_init(void)
{
	int ret;

	if (max_syn == 0 || window_ms == 0) {
		pr_err("mqtt_synlimit: max_syn and window_ms must be > 0\n");
		return -EINVAL;
	}

	get_random_bytes(&hash_seed, sizeof(hash_seed));

	ret = nf_register_net_hooks(&init_net, synlimit_ops, ARRAY_SIZE(synlimit_ops));
	if (ret) {
		pr_err("mqtt_synlimit: nf_register_net_hooks failed (%d)\n", ret);
		return ret;
	}
	pr_info("mqtt_synlimit: loaded (IPv4+IPv6), port=%u max_syn=%u window_ms=%u\n",
		port, max_syn, window_ms);
	return 0;
}

static void __exit synlimit_exit(void)
{
	nf_unregister_net_hooks(&init_net, synlimit_ops, ARRAY_SIZE(synlimit_ops));
	pr_info("mqtt_synlimit: unloaded, saw %lld SYN, dropped %lld\n",
		atomic64_read(&total_syn), atomic64_read(&total_dropped));
}

module_init(synlimit_init);
module_exit(synlimit_exit);
