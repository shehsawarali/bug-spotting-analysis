# B01  no         found in every run at both ends (3/3 at N=2 and 3/3 at N=34)
# B03  yes        found 1/3 at N=2 and 0/3 at N=34
# B06  no         found in every run at both ends (3/3 at N=1 and 3/3 at N=34)
# B08  yes        found 3/3 at N=1 and 1/3 at N=34
# B10  no         found in every run at both ends (3/3 at N=1 and 3/3 at N=34)
# B13  yes        found 1/3 at N=1 and 1/3 at N=34
# B14  yes        found 3/3 at N=1 and 2/3 at N=34
# B15  no         low severity
# B16  yes        found 3/3 at N=1 and 2/3 at N=34
# B17  yes        found 3/3 at N=1 and 2/3 at N=34
# B18  no         found in every run at both ends (3/3 at N=2 and 3/3 at N=34)
# B20  no         low severity
# B21  yes        found 3/3 at N=2 and 1/3 at N=34
# B22  yes        found 3/3 at N=2 and 2/3 at N=34
# B23  yes        found 3/3 at N=1 and 0/3 at N=34
# B24  no         found in every run at both ends (3/3 at N=1 and 3/3 at N=34)
# B25  no         found in every run at both ends (3/3 at N=2 and 3/3 at N=34)
# B26  yes        found 3/3 at N=2 and 2/3 at N=34
# B27  no         found in every run at both ends (3/3 at N=1 and 3/3 at N=34)
# B28  no         found in every run at both ends (3/3 at N=2 and 3/3 at N=34)
# B29  yes        found 3/3 at N=1 and 2/3 at N=34
# B30  undecided  N=34 has 2 reviews, not 3
# B31  no         found in every run at both ends (3/3 at N=1 and 3/3 at N=34)
# B32  no         found in every run at both ends (3/3 at N=2 and 3/3 at N=34)
# B33  no         low severity
# credited by hand: results/shehsawarali-qwen3.8-flash-fulldiff-B03-n1_2_34-s630/gauze_B03_N02/r1.json
# credited by hand: results/shehsawarali-qwen3.8-flash-fulldiff-B27-n1_34-s637/gauze_B27_N01/r1.json
# credited by hand: results/shehsawarali-qwen3.8-flash-fulldiff-B31-n1_34-s630/gauze_B31_N01/r1.json
# credited by hand: results/shehsawarali-qwen3.8-flash-fulldiff-B31-n1_34-s637/gauze_B31_N34/r1.json
# skip results/shehsawarali-qwen3.8-flash-fulldiff-B30-n1_34-s630/gauze_B30_N34/r1.json (status no_done)
# not counted: results/qwen3.8-flash (no settings.txt: not a results folder made by exp.sh)
# counted: 111 folders, MODEL=opencode/qwen3.8-flash, OPENCODE_VERSION=1.19.4, OPENCODE_JSON=8d74c2d085060592, REVIEW_PROMPT=ba64bd5f7c443d49
# step 2: 11 bugs x 3 seeds = 33 experiments, 99 reviews; 1 bugs not decided yet (see their lines above, then run this again)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=630 BUG_SET=B03 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=630 BUG_SET=B08 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=630 BUG_SET=B13 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=630 BUG_SET=B14 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=630 BUG_SET=B16 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=630 BUG_SET=B17 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=630 BUG_SET=B21 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=630 BUG_SET=B22 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=630 BUG_SET=B23 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=630 BUG_SET=B26 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=630 BUG_SET=B29 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=632 BUG_SET=B03 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=632 BUG_SET=B08 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=632 BUG_SET=B13 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=632 BUG_SET=B14 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=632 BUG_SET=B16 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=632 BUG_SET=B17 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=632 BUG_SET=B21 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=632 BUG_SET=B22 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=632 BUG_SET=B23 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=632 BUG_SET=B26 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=632 BUG_SET=B29 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=637 BUG_SET=B03 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=637 BUG_SET=B08 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=637 BUG_SET=B13 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=637 BUG_SET=B14 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=637 BUG_SET=B16 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=637 BUG_SET=B17 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=637 BUG_SET=B21 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=637 BUG_SET=B22 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=637 BUG_SET=B23 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=637 BUG_SET=B26 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/qwen3.8-flash MODE=fulldiff REPEATS=1 SEED=637 BUG_SET=B29 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
