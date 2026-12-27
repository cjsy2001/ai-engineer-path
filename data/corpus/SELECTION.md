# Corpus selection

Written by `exercises/rag_fetch_corpus.py` (spec 003, research.md R-01).

Date fetched: 2026-12-26.

## Rule

Fixed before any retrieval score existed:

1. the records of spec 001, copied unchanged from `data/advisories/osv/`;
2. the widely known advisories named in the script;
3. for each of pip, npm, maven, go: the 75 most recently published advisories that are GitHub-reviewed and not withdrawn at fetch time.

Repeats are removed. The rule asks for at least 300 records; when the total is lower, step 3 takes one more per ecosystem, the same number for each, until it is met.
A record that the secret scan flags is left out by id and is listed below; no record is
edited.

Total: 318 records.

## Spec 001 (24)

- GHSA-479r-gv45-rqj9
- GHSA-4fjg-2h4q-fwg3
- GHSA-4mjw-xr5x-prpc
- GHSA-4pxc-9x5p-39fc
- GHSA-5rg2-xv9j-gv5p
- GHSA-6wmf-3r64-vcwv
- GHSA-8g3h-c45c-7pg3
- GHSA-97x5-8pm7-xfp7
- GHSA-984c-w4rc-mv87
- GHSA-g38r-8gmr-ghrf
- GHSA-gx55-p8g7-p3fh
- GHSA-hmmp-q352-cg4j
- GHSA-hwp8-w8pv-xq8f
- GHSA-m823-94r5-rmmj
- GHSA-pjj3-3jg9-6632
- GHSA-qwr2-h49j-j5m8
- GHSA-r5w3-c3gf-w53h
- GHSA-rv4q-c6mr-wxp7
- GHSA-v773-3wx6-qc35
- GHSA-vxwm-8m4v-3m2w
- GHSA-w757-4qv9-mghp
- GHSA-x24x-6cph-g679
- GHSA-x786-6gw9-p85p
- GHSA-xj2x-f8qw-37mr

## Widely known (12)

- GHSA-jfh8-c2jp-5v3q
- GHSA-7rjr-3q55-vv33
- GHSA-36p3-wjmg-h94x
- GHSA-599f-7c49-w659
- GHSA-j77q-2qqg-6989
- GHSA-qxxx-2pp7-5hmx
- GHSA-8q59-q68h-6hv4
- GHSA-jf85-cpcp-j695
- GHSA-xvch-5gv4-984h
- GHSA-qppj-fm5r-hxr3
- GHSA-6c3j-c64m-qhgq
- GHSA-mh6f-8j2x-4483

## Newest: pip (71)

- GHSA-wm65-64rq-rh8r
- GHSA-26xg-pprf-xrpv
- GHSA-q57w-g8rw-8595
- GHSA-cj6c-8r52-wgg4
- GHSA-38q3-4r84-crr8
- GHSA-qmjv-pqjf-57mh
- GHSA-56qh-7rgp-wfgr
- GHSA-6v4p-4w5x-9fp2
- GHSA-5fhc-4v76-7q52
- GHSA-cmj4-5g24-pp37
- GHSA-xmww-55xg-h3vc
- GHSA-rr9w-vmjp-9cg9
- GHSA-jqc8-qjfv-5m6r
- GHSA-5948-5q78-cvg6
- GHSA-qc22-rmgc-vg94
- GHSA-v267-gpq6-pvhv
- GHSA-wh26-m7f7-f77g
- GHSA-fph3-ppxq-vg3g
- GHSA-94v4-2fvf-ff8p
- GHSA-vr25-6vrh-869j
- GHSA-28fh-3wp4-rx6v
- GHSA-xwg7-7579-vg67
- GHSA-f5rx-pv38-28f9
- GHSA-82ww-mx23-fmq6
- GHSA-fcw5-h6vw-hqqh
- GHSA-wwxm-35r5-c6vw
- GHSA-q3p5-v4g2-85hm
- GHSA-88pj-cgpg-492r
- GHSA-gxwc-9pfr-x84p
- GHSA-xx49-6mph-j9xm
- GHSA-8w9h-qcf8-jg86
- GHSA-8hwc-9vw4-p6q9
- GHSA-vmv4-587g-282m
- GHSA-3pfc-79r8-p8r7
- GHSA-mgv8-5r6j-2gjq
- GHSA-ccv3-xq4j-5gw7
- GHSA-6w35-hmhh-pv63
- GHSA-vwcw-r26r-22cc
- GHSA-8rrx-5c4m-whxc
- GHSA-cx9c-3cc5-gg94
- GHSA-g52p-phr3-hvx9
- GHSA-79vf-xh44-8cpm
- GHSA-ppqv-h89f-6q9p
- GHSA-976q-w6ch-6w82
- GHSA-7fqg-chmv-c89g
- GHSA-m7hp-ffpv-6jhv
- GHSA-f5mx-f697-fcp9
- GHSA-x6qc-fv74-f8r2
- GHSA-6x95-wq6m-qwpf
- GHSA-c57w-9q2x-54pc
- GHSA-x88r-fhx7-52h6
- GHSA-fpxw-qr53-pxfp
- GHSA-grm3-hcqf-hm28
- GHSA-p9cj-vqc4-6qf6
- GHSA-jcqr-c9r9-vgjh
- GHSA-5qxg-3g64-7g62
- GHSA-fmp2-7mgr-gp5h
- GHSA-x9cq-qqfm-8972
- GHSA-7mx6-8qvh-pvc4
- GHSA-gqj6-5294-r46r
- GHSA-hjx8-83j4-9x3q
- GHSA-x3f4-g3q6-f985
- GHSA-69rv-9gxw-r2jh
- GHSA-gvhc-qmqx-22pq
- GHSA-vggp-mrgc-7g8j
- GHSA-j77v-qg7h-37qr
- GHSA-v72p-9mx4-gh3c
- GHSA-h4mc-mqxc-5vrm
- GHSA-6hxh-7x44-pwfg
- GHSA-8f2v-28m2-26xx
- GHSA-f37p-fqrx-f498

## Newest: npm (72)

- GHSA-f37j-mqhm-fvh9
- GHSA-wppr-qmp4-w627
- GHSA-4pqj-3c56-5fqq
- GHSA-crg9-c62w-j2p5
- GHSA-q9j5-4xr6-xqqw
- GHSA-8xxh-v4vc-qvm4
- GHSA-4wvr-f35r-f8w4
- GHSA-72p2-79fg-pvph
- GHSA-5mrc-77hj-xjxv
- GHSA-67qx-9g9r-35qr
- GHSA-5hp9-7522-fv96
- GHSA-8g6g-w2rq-xcmc
- GHSA-x439-jhfh-v9x2
- GHSA-f3h5-h6ch-chp2
- GHSA-42h4-gpjh-8xhf
- GHSA-qx47-vpjg-465w
- GHSA-f3vc-4w2g-4762
- GHSA-5pwf-qwq7-cwxj
- GHSA-pvqx-4ghw-x6gp
- GHSA-fchq-xxfc-3c5m
- GHSA-jg5c-8mvg-5wph
- GHSA-mc5p-3gj7-h877
- GHSA-67xj-gfww-g738
- GHSA-q747-mqgr-4gh7
- GHSA-6746-99mh-37fc
- GHSA-6454-5x88-m6jw
- GHSA-j89j-5m6r-cr2q
- GHSA-cfx6-c7xx-c77g
- GHSA-5v8x-rm7w-m4c7
- GHSA-7pqp-3q23-mwr8
- GHSA-gvwc-5hr5-44p8
- GHSA-r9w7-75q6-r884
- GHSA-f763-mv98-7rv9
- GHSA-4j9p-q6f9-vmwg
- GHSA-25pm-c39m-65gr
- GHSA-r86g-382c-jjp2
- GHSA-gwfx-7pfc-xg68
- GHSA-p4f5-76q4-ffq7
- GHSA-rfgr-cjwv-66j6
- GHSA-9q2g-22gh-hmgg
- GHSA-3jf7-33vc-hgf4
- GHSA-m4jg-6w3q-gm86
- GHSA-2mw9-3rwf-qwcg
- GHSA-27g4-8gfp-mm2j
- GHSA-v5f6-vr9p-5pr6
- GHSA-8294-qrgq-r2pw
- GHSA-x7w9-v9f4-288p
- GHSA-9mw5-7p28-rvv4
- GHSA-579h-4cfp-fh53
- GHSA-qw8j-4xj7-6f28
- GHSA-p8mc-r577-q897
- GHSA-wpxp-gqx6-4p5w
- GHSA-hmvv-g278-4x95
- GHSA-mf59-3w52-vvfv
- GHSA-j4r8-p2w5-vqg7
- GHSA-xgcf-vwwf-555c
- GHSA-3422-566c-6jgv
- GHSA-vj8w-6ggc-jp53
- GHSA-x6rf-prwv-q8pp
- GHSA-8fq9-3c25-x53p
- GHSA-8882-8vh7-g5jc
- GHSA-x9gr-mm2r-m58r
- GHSA-g5c8-w9fp-h5vm
- GHSA-xv5j-cwgj-22r4
- GHSA-5j8x-q7q6-58j5
- GHSA-qh3v-q696-68m4
- GHSA-hvvp-67p3-j379
- GHSA-8q4p-mhxr-fq83
- GHSA-6j45-w2wp-gg6g
- GHSA-h8xp-g5cq-35xw
- GHSA-m735-6r63-9h7q
- GHSA-33x2-jv8j-4cxv

## Newest: maven (67)

- GHSA-xq25-2x9w-94w9
- GHSA-qcqm-7432-wg7r
- GHSA-6jpj-522x-53vv
- GHSA-q49f-qmq2-hgc9
- GHSA-vm58-h4v3-qw6w
- GHSA-4cw7-9wf6-5536
- GHSA-g499-5qm8-4grm
- GHSA-f4gj-9m66-8rcx
- GHSA-7c7p-4mff-c9vg
- GHSA-w858-46wv-v45w
- GHSA-5hgj-6j53-p729
- GHSA-2pf8-52jh-5x3m
- GHSA-g2p2-75pc-2pm6
- GHSA-q4r3-45q2-2846
- GHSA-hcrc-q55c-m29x
- GHSA-xfv2-cqh5-2wc4
- GHSA-gw7g-m6j7-48mw
- GHSA-7574-87vg-px7c
- GHSA-m257-f4fp-gr9f
- GHSA-fv8q-rwj8-2c55
- GHSA-jrxx-w2m8-5hf5
- GHSA-mq5m-fmj8-28hr
- GHSA-qfq7-8jgh-2272
- GHSA-2c7x-4vwq-c58v
- GHSA-65mr-5frw-93xf
- GHSA-3xvw-cfcr-v3h7
- GHSA-hgm3-wq4h-8vvq
- GHSA-4v26-c537-jvxc
- GHSA-9wf2-fcgq-vxhq
- GHSA-9vfc-p7x6-xxwh
- GHSA-9j5h-q8xc-hppq
- GHSA-37mm-jp7f-64jp
- GHSA-5v3x-f56f-2xm8
- GHSA-wc3v-48j7-xf57
- GHSA-vv34-hm2r-7h59
- GHSA-8w5h-q76f-7mc7
- GHSA-3x82-qq72-g4p3
- GHSA-q786-2x7v-hqmc
- GHSA-52wv-cgfg-4j6x
- GHSA-6wcq-4vx6-rx53
- GHSA-wq8c-j948-fxjx
- GHSA-hw87-7mx2-47cw
- GHSA-hc48-gfrw-vp96
- GHSA-q4wx-wj4j-4657
- GHSA-qj63-3vrg-vcfx
- GHSA-cxjx-4v5m-2vfx
- GHSA-j78m-9g88-c867
- GHSA-qrf8-rpgm-gx6r
- GHSA-jvvm-h938-83p5
- GHSA-pmw7-2mfv-4592
- GHSA-cg9w-r5g6-cxq5
- GHSA-p83c-4wj9-p6w9
- GHSA-2rgg-r783-mrx4
- GHSA-7qh7-rghh-698h
- GHSA-3j86-pj9g-jchr
- GHSA-5jqp-rc23-6528
- GHSA-c4ww-8wjx-7f4w
- GHSA-2www-j5fx-7287
- GHSA-33cv-52c3-g6g9
- GHSA-3xhv-rg28-9w64
- GHSA-6c5p-fc94-w7q4
- GHSA-mq7h-p8jq-h3pp
- GHSA-mxcr-j5q5-7m98
- GHSA-482h-9v2m-w23f
- GHSA-2v9w-34q6-wpqx
- GHSA-mqwm-5m85-gmcv
- GHSA-w78c-w6vf-rw82

## Newest: go (72)

- GHSA-28q5-j9qm-gx35
- GHSA-m62h-gqp7-9jrw
- GHSA-rc2h-3q45-5h55
- GHSA-7cfq-22r6-qp73
- GHSA-22pj-m7g6-rh43
- GHSA-v4w4-w6jm-frqw
- GHSA-w2xj-4v44-6rqr
- GHSA-6jjj-57g2-ph6c
- GHSA-gxhm-8569-26mq
- GHSA-pr5r-qq8m-ppjq
- GHSA-6vhf-4wcm-2r83
- GHSA-g5mh-6738-qgh9
- GHSA-mqfw-f48p-2vc8
- GHSA-x885-hr98-9crg
- GHSA-r7g8-78wq-m666
- GHSA-xx8h-gw9m-m95p
- GHSA-f72x-6fm6-94rq
- GHSA-2r59-v6hw-47v8
- GHSA-55x7-cxhh-m8j3
- GHSA-96f3-j94p-x9jv
- GHSA-55vq-g34m-xp8f
- GHSA-93hm-8q29-c8cr
- GHSA-45f2-5q3r-xgg6
- GHSA-738m-7888-jfv8
- GHSA-6wwm-chj6-h3p2
- GHSA-qchr-fph4-5x9f
- GHSA-2grc-qr7q-6m36
- GHSA-mxrh-2rxr-6mqc
- GHSA-xgxf-49p8-rqqp
- GHSA-mgh6-c957-m897
- GHSA-8w7m-q6hg-mfqm
- GHSA-hcvx-6gpv-2x44
- GHSA-4h7c-rcfg-mqmw
- GHSA-374v-j3m9-frpm
- GHSA-h9jm-vfr6-ppcp
- GHSA-4j3m-92w4-89g3
- GHSA-rh46-vc3j-w2w3
- GHSA-jjv7-h974-mjch
- GHSA-2crx-44xc-8wq7
- GHSA-g435-phf9-7g5m
- GHSA-r567-vfff-9c27
- GHSA-vwc3-94w5-r373
- GHSA-94hp-7c48-x2x3
- GHSA-7vw6-2xxx-fch6
- GHSA-9gqj-583v-mpqp
- GHSA-7m6f-j3gp-2r53
- GHSA-cxwg-46mx-q8hf
- GHSA-635j-qv98-9275
- GHSA-rr2c-p22p-6r9r
- GHSA-8jw7-82jp-wr2c
- GHSA-gf6w-6mxv-5fj4
- GHSA-w44g-8m76-8gc5
- GHSA-7p2q-4xvg-vxc6
- GHSA-qm8v-g4f9-qhjx
- GHSA-vm84-8c4p-64hx
- GHSA-6ppq-9x26-5r92
- GHSA-92r4-rpw3-7cwm
- GHSA-2mwr-p8j5-rm33
- GHSA-vxjw-gv4f-vq58
- GHSA-cqhp-ggp7-58qj
- GHSA-hhpj-h56m-9f2p
- GHSA-6m9p-4h64-m6vh
- GHSA-qpgj-64qg-5m4r
- GHSA-jp25-wc3w-p9xp
- GHSA-vf52-ppm4-c35w
- GHSA-jm57-r6vj-mwg9
- GHSA-6v6c-4cxg-cc93
- GHSA-3g5q-cfh2-cq67
- GHSA-955h-xwp6-26x3
- GHSA-637h-v79h-mvqf
- GHSA-4whp-jx7j-xvrm
- GHSA-r48v-r4vw-h9v8

## Left out (0)

None.

## Not usable (0)

None.
