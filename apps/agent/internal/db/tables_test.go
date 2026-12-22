package db

import (
	"strings"
	"testing"
)

const sampleTOC = `;
; Archive created at 2026-12-21
216; 1259 16386 TABLE public customers northwind
215; 1259 16385 SEQUENCE public customers_id_seq northwind
3453; 0 0 SEQUENCE OWNED BY public customers_id_seq northwind
220; 1259 16408 TABLE public orders northwind
219; 1259 16407 SEQUENCE public orders_id_seq northwind
3454; 0 0 SEQUENCE OWNED BY public orders_id_seq northwind
3278; 2604 16389 DEFAULT public customers id northwind
3280; 2604 16411 DEFAULT public orders id northwind
3441; 0 16386 TABLE DATA public customers northwind
3445; 0 16408 TABLE DATA public orders northwind
3456; 0 0 SEQUENCE SET public customers_id_seq northwind
3457; 0 0 SEQUENCE SET public orders_id_seq northwind
3284; 2606 16393 CONSTRAINT public customers customers_pkey northwind
3291; 2606 16415 CONSTRAINT public orders orders_pkey northwind
3289; 1259 16436 INDEX public orders_customer northwind
3294; 2606 16416 FK CONSTRAINT public orders orders_customer_id_fkey northwind
`

const sampleSQL = `CREATE INDEX orders_customer ON public.orders USING btree (customer_id);
ALTER SEQUENCE public.customers_id_seq OWNED BY public.customers.id;
ALTER SEQUENCE public.orders_id_seq OWNED BY public.orders.id;
`

func TestSelectTOCKeepsEverythingOfTheChosenTableButForeignKeys(t *testing.T) {
	list, n := selectTOC(sampleTOC, sampleSQL, []string{"public.orders"})
	if n != 8 {
		t.Fatalf("expected 8 entries, got %d:\n%s", n, list)
	}
	for _, must := range []string{"TABLE public orders", "TABLE DATA public orders", "DEFAULT public orders id",
		"SEQUENCE public orders_id_seq", "SEQUENCE OWNED BY public orders_id_seq", "SEQUENCE SET public orders_id_seq",
		"CONSTRAINT public orders orders_pkey", "INDEX public orders_customer"} {
		if !strings.Contains(list, must) {
			t.Errorf("missing %q in\n%s", must, list)
		}
	}
	for _, mustNot := range []string{"customers", "FK CONSTRAINT"} {
		if strings.Contains(list, mustNot) {
			t.Errorf("unexpected %q in\n%s", mustNot, list)
		}
	}
}

func TestValidateTablesWantsSchemaDotTable(t *testing.T) {
	if err := ValidateTables([]string{"public.customers", "sales.q4_orders"}); err != nil {
		t.Fatal(err)
	}
	for _, bad := range []string{"customers", "public.", "a.b.c", "public.x; drop", `"public"."x"`} {
		if ValidateTables([]string{bad}) == nil {
			t.Errorf("%q should be refused", bad)
		}
	}
}
