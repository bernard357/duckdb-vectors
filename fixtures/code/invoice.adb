package body Invoice is

   type Amounts is array (Positive range <>) of Integer;

   function Total (Values : Amounts) return Integer is
      Sum : Integer := 0;
   begin
      for Value of Values loop
         Sum := Sum + Value;
      end loop;
      return Sum;
   end Total;

end Invoice;
